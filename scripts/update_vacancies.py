#!/usr/bin/env python3
"""Public government recruitment notice discovery; unverified leads are never called open vacancies."""
import hashlib,json,re,ssl,sys
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urljoin,urlparse,urldefrag
from urllib.request import Request,urlopen
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1]
NOW=datetime.now(ZoneInfo("Asia/Kolkata"))
TODAY=NOW.date().isoformat()
NURSING=re.compile(r"\b(nurs(?:e|es|ing)|gnm|staff\s*nurse|nursing\s*officer|community\s*health\s*officer)\b",re.I)
ITI=re.compile(r"\b(technical\s*assistant|data\s*entry|clerk|programmer|information\s*technology|computer\s*operator|graduate|combined\s*examination|software\s*engineer|system\s*administrator|ssc\s*cgl|multi[- ]tasking)\b",re.I)
RECRUIT=re.compile(r"recruitment|vacanc(?:y|ies)|employment|appointment|advertisement|notification|apply\s*online|staff\s*nurse|nursing\s*officer|gnm|technical\s*assistant",re.I)
# Result-stage announcements are not new vacancies.
NON_VACANCY=re.compile(r"answer keys?|interview|screening test|written examination|select(?:ion)? list|admit card|hall ticket|results? declared|syllabus",re.I)
# Prevent a general ICAR notice from appearing alongside the separately verified
# T-3 IT and T-4 IT post entries. Do not suppress unrelated ICAR examinations.
ICAR_T3_T4=re.compile(r"(?:centralized combined examination|centralized combined recruitment|technical assistant\\s*\\(t-?3\\))",re.I)
def recruitment_duplicate(job,records):
    if job.get("verification")=="verified":return False
    blob=" ".join(str(job.get(k) or "") for k in ("name","post","org","notice_url","source_url"))
    if ("icar" in blob.lower() or "asrb" in blob.lower()) and ICAR_T3_T4.search(blob):
        return any(r.get("id") in ("asrb-icar-2026-t3-it","asrb-icar-2026-t4-it") and r.get("verification")=="verified" for r in records)
    return False

def is_valid_lead(job):
    if job.get("verification")=="verified":return True
    title=job.get("name","")
    if NON_VACANCY.search(title):return False
    if job.get("id","").startswith("notice-") and any(x in (job.get("post","").lower()) for x in ["post graduate degree", "m.e/m.tech"]):return False
    return True
def read(path,default):
    try: return json.loads((ROOT/path).read_text(encoding="utf8"))
    except (OSError,ValueError): return default
def write(path,obj):
    p=ROOT/path;p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(obj,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
class Links(HTMLParser):
    def __init__(self):
        super().__init__();self.links=[];self.href=None;self.parts=[]
    def handle_starttag(self,tag,attrs):
        if tag=="a": self.href=dict(attrs).get("href","");self.parts=[]
    def handle_data(self,data):
        if self.href is not None:self.parts.append(data)
    def handle_endtag(self,tag):
        if tag=="a" and self.href is not None:
            title=" ".join(" ".join(self.parts).split())
            if title:self.links.append((self.href,title))
            self.href=None;self.parts=[]
def inspect_notice(url):
    """Inspect a linked official HTML/PDF; this only identifies candidate posts."""
    req=Request(url,headers={"User-Agent":"Mozilla/5.0","Accept":"text/html,application/pdf"})
    with urlopen(req,timeout=10,context=ssl.create_default_context()) as res:
        raw=res.read(2200000)
        ct=res.headers.get("Content-Type","")
        if "pdf" in ct or url.lower().endswith(".pdf"):
            try:
                from pypdf import PdfReader
                pdf=PdfReader(BytesIO(raw),strict=False)
                return "\n".join((pg.extract_text() or "") for pg in pdf.pages[:5])[:30000]
            except Exception:return ""
        if "html" not in ct:return ""
        class Plain(HTMLParser):
            def __init__(self):super().__init__();self.parts=[];self.skip=0
            def handle_starttag(self,tag,attrs):
                if tag in ("script","style","nav","footer"):self.skip+=1
                if tag in ("p","li","h1","h2","h3","td","br"):self.parts.append("\n")
            def handle_endtag(self,tag):
                if tag in ("script","style","nav","footer") and self.skip:self.skip-=1
            def handle_data(self,txt):
                if not self.skip:self.parts.append(txt)
        p=Plain();p.feed(raw.decode("utf-8","replace"))
        return "".join(p.parts)[:45000]

def discover_wbhealth(source,history):
    """Official live-registration list. A listed open window is not a full eligibility check."""
    from bs4 import BeautifulSoup
    req=Request(source["url"],headers={"User-Agent":"Mozilla/5.0","Accept":"text/html"})
    with urlopen(req,timeout=12,context=ssl.create_default_context()) as res:
        html=res.read(900000).decode(res.headers.get_content_charset() or "utf-8","replace")
    soup=BeautifulSoup(html,"html.parser")
    found=[];seen=set()
    for row in soup.select("tr"):
        cells=[" ".join(t.stripped_strings) for t in row.find_all(["th","td"],recursive=False)]
        whole=" ".join(cells)
        if not whole or "Last Date for Registration" not in whole:continue
        if not re.search(r"Online Application is Open",whole,re.I):continue
        match=re.search(r"Last Date for Registration is\s*(\d{1,2}\s+[A-Za-z]+\s+20\d{2})",whole,re.I)
        if not match:continue
        try:registration=datetime.strptime(match.group(1),"%d %b %Y").date().isoformat()
        except ValueError:
            try:registration=datetime.strptime(match.group(1),"%d %B %Y").date().isoformat()
            except ValueError:continue
        if registration<TODAY:continue
        post=cells[1] if len(cells)>1 else cells[0]
        programme=cells[2] if len(cells)>2 else ""
        if len(post)>150 or len(post)<5 or len(programme)>140:continue
        target="nursing" if NURSING.search(post) else ("iti" if ITI.search(post) else None)
        if target not in source["targets"]:continue
        key=(target,post.lower(),programme.lower())
        if key in seen:continue
        seen.add(key)
        # Known official Cooch Behar posts keep stable IDs and all reviewed detail.
        p=(post+" "+programme).lower()
        if "staff nurse" in p and "nuhm" in p and "purulia" not in p:ident="cooch-nuhm-2026-11-26"
        elif "staff nurse" in p and "hcp" in p:ident="cooch-hcp-2026-11-26"
        elif "community nurse" in p and "nmhp" in p:ident="cooch-nmhp-2026-11-26"
        else:ident="wbhealth-"+hashlib.sha256(("|".join(key)).encode()).hexdigest()[:16]
        first=history.setdefault(ident,TODAY)
        if ident.startswith("wbhealth-"):
            try:
                if (NOW.date()-__import__("datetime").date.fromisoformat(first)).days>45:continue
            except ValueError:continue
        found.append({"id":ident,"name":post+" — "+programme,"post":post,"org":"West Bengal Health — "+programme,
            "state":"West Bengal","category":"State","verification":"needs_review",
            "is_open_confirmed":False,"registration_open_confirmed":True,"seats":None,
            "ur":None,"fee":None,"pay":None,"age":None,
            "eligibility":"Registration window confirmed on official WB Health portal; post-specific education, domicile, category and other requirements still need verification in the full notification.",
            "medical":"Not verified","apply_url":source["url"],"notice_url":source["url"],
            "registration_deadline":registration,"deadline":registration,"first_seen":first,
            "last_seen":TODAY,"source_url":source["url"]})
    return found

def discover(source,history):
    if source.get('kind')=='wbhealth_portal':return discover_wbhealth(source,history)
    req=Request(source["url"],headers={"User-Agent":"Mozilla/5.0","Accept":"text/html"})
    with urlopen(req,timeout=12,context=ssl.create_default_context()) as res:
        if "html" not in res.headers.get("Content-Type",""):raise ValueError("source is not HTML")
        html=res.read(650000).decode(res.headers.get_content_charset() or "utf-8","replace")
    parser=Links();parser.feed(html)
    host=urlparse(source["url"]).hostname
    leads=[];followed=0;seen=set()
    for href,title in parser.links:
        title=" ".join(title.split())[:220]
        if len(title)<12 or not RECRUIT.search(title) or NON_VACANCY.search(title):continue
        if re.search(r"\b(?:201\d|202[0-5])\b",title):continue
        full=urldefrag(urljoin(source["url"],href))[0]
        h=urlparse(full).hostname
        if not full.startswith("https://") or not h or (h!=host and not h.endswith("."+host)):continue
        if full.rstrip("/")==source["url"].rstrip("/") or full in seen:continue
        seen.add(full)
        target="nursing" if NURSING.search(title) else ("iti" if ITI.search(title) else None)
        description=title
        if target is None and followed<6 and len(title)>22:
            followed+=1
            try:
                body=inspect_notice(full)
                match=next((ln.strip()[:180] for ln in body.splitlines() if 25<len(ln.strip())<500 and (NURSING.search(ln) or ITI.search(ln))),None)
                if match:
                    target="nursing" if NURSING.search(match) else "iti";description=match
            except Exception:pass
        if target not in source["targets"]:continue
        ident="notice-"+hashlib.sha256((target+"|"+full.lower()).encode()).hexdigest()[:18]
        first=history.setdefault(ident,TODAY)
        try:
            if (NOW.date()-__import__("datetime").date.fromisoformat(first)).days>14:continue
        except ValueError:continue
        leads.append({"id":ident,"target":target,"name":title,"post":description,"org":source["name"],"state":source["state"],"category":"State" if source["state"]!="India" else "Central","tag":"NOTICE FOUND — VERIFY OPENING","verification":"needs_review","is_open_confirmed":False,"seats":None,"ur":None,"fee":None,"pay":None,"age":None,"eligibility":"Official recruitment link discovered; eligibility, seats, fee, opening status and deadline NOT verified.","medical":"Not verified","apply_url":None,"notice_url":full,"deadline":None,"registration_deadline":None,"first_seen":first,"last_seen":TODAY,"source_url":source["url"]})
    return leads[:40]

def keep(job):
    deadline=job.get("registration_deadline") or job.get("deadline")
    if deadline and re.fullmatch(r"20\d\d-\d\d-\d\d",str(deadline)) and deadline<TODAY:return False
    if not deadline and job.get("verification")=="needs_review":
        try: return (NOW.date()-datetime.fromisoformat(job.get("last_seen",job.get("first_seen"))).date()).days<=14
        except (ValueError,TypeError):return False
    return True
def main():
    sources=read("config/sources.json",[])
    new={"iti":[],"nursing":[]};results=[]
    history=read("data/discovery-history.json",{})
    # Most official recruitment portals have slow responses. Concurrent bounded scans
    # allow all configured sources to be attempted within the hosted-run limit.
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures={pool.submit(discover,source,history):source for source in sources}
        for future in as_completed(futures):
            source=futures[future]
            try:
                found=future.result()
                for j in found:
                    target=j.get("target") or ("nursing" if NURSING.search(j.get("post","")) else "iti")
                    if target in new:new[target].append(j)
                results.append({"source":source["name"],"ok":True,"candidates":len(found)})
            except Exception as e:
                results.append({"source":source["name"],"ok":False,"error":str(e)[:140]})
    results.sort(key=lambda r:r["source"])
    counts={}
    for target in ("iti","nursing"):
        previous=read("data/"+target+".json",{"vacancies":[]}).get("vacancies",[])
        records={j["id"]:j for j in previous if j.get("id") and keep(j)}
        for j in new[target]:
            if j["id"] in records:
                records[j["id"]]["last_seen"]=TODAY
                records[j["id"]]["registration_deadline"]=j.get("registration_deadline") or records[j["id"]].get("registration_deadline")
                records[j["id"]]["registration_open_confirmed"]=j.get("registration_open_confirmed",records[j["id"]].get("registration_open_confirmed",False))
            else:records[j["id"]]=j
        records=[j for j in records.values() if keep(j) and is_valid_lead(j)]
        records=sorted([j for j in records if not recruitment_duplicate(j,records)],key=lambda j:(j.get("deadline") or "9999",j.get("name","")))
        counts[target]=len(records)
        write("data/"+target+".json",{"schema_version":1,"target":target,"updated_at":NOW.isoformat(),"disclaimer":"These are UNVERIFIED notice links, not confirmed open positions or verified eligibility. Check official notice.", "vacancies":records})
    successes=sum(r["ok"] for r in results)
    write("data/discovery-history.json",history)
    write("data/status.json",{"schema_version":1,"last_attempt_at":NOW.isoformat(),"last_success_at":NOW.isoformat() if successes else None,"source_count":len(sources),"source_success_count":successes,"source_failed_count":len(sources)-successes,"coverage_complete":False,"record_counts":counts,"source_results":results,"coverage_notice":"Not exhaustive: a successful fetch does not guarantee notices are parsed. Some portals require JavaScript, captcha, login or manual PDF review. No claim of every vacancy.","automation":"GitHub Actions scheduled for 08:00 IST; execution can be delayed."})
    print(json.dumps({"sources_ok":successes,"sources_total":len(sources),"count":counts}))
    if not successes:sys.exit("No official pages successfully fetched")
if __name__=="__main__":main()
