#!/usr/bin/env python3
"""Public government recruitment notice discovery; unverified leads are never called open vacancies."""
import hashlib,json,re,ssl,sys
from io import BytesIO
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

def discover(source,history):
    req=Request(source["url"],headers={"User-Agent":"Mozilla/5.0","Accept":"text/html"})
    with urlopen(req,timeout=12,context=ssl.create_default_context()) as res:
        if "html" not in res.headers.get("Content-Type",""):raise ValueError("source is not HTML")
        html=res.read(650000).decode(res.headers.get_content_charset() or "utf-8","replace")
    parser=Links();parser.feed(html)
    host=urlparse(source["url"]).hostname
    leads=[];followed=0;seen=set()
    for href,title in parser.links:
        title=" ".join(title.split())[:220]
        if len(title)<12 or not RECRUIT.search(title):continue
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
        leads.append({"id":ident,"name":title,"post":description,"org":source["name"],"state":source["state"],"category":"State" if source["state"]!="India" else "Central","tag":"NOTICE FOUND — VERIFY OPENING","verification":"needs_review","is_open_confirmed":False,"seats":None,"ur":None,"fee":None,"pay":None,"age":None,"eligibility":"Official recruitment link discovered; eligibility, seats, fee, opening status and deadline NOT verified.","medical":"Not verified","apply_url":None,"notice_url":full,"deadline":None,"registration_deadline":None,"first_seen":first,"last_seen":TODAY,"source_url":source["url"]})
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
    for source in sources:
        try:
            found=discover(source,history)
            for j in found:new["nursing" if NURSING.search(j["name"]) else "iti"].append(j)
            results.append({"source":source["name"],"ok":True,"candidates":len(found)})
        except Exception as e:results.append({"source":source["name"],"ok":False,"error":str(e)[:140]})
    counts={}
    for target in ("iti","nursing"):
        previous=read("data/"+target+".json",{"vacancies":[]}).get("vacancies",[])
        records={j["id"]:j for j in previous if j.get("id") and keep(j)}
        for j in new[target]:
            if j["id"] in records:records[j["id"]]["last_seen"]=TODAY
            else:records[j["id"]]=j
        records=sorted([j for j in records.values() if keep(j)],key=lambda j:(j.get("deadline") or "9999",j.get("name","")))
        counts[target]=len(records)
        write("data/"+target+".json",{"schema_version":1,"target":target,"updated_at":NOW.isoformat(),"disclaimer":"These are UNVERIFIED notice links, not confirmed open positions or verified eligibility. Check official notice.", "vacancies":records})
    successes=sum(r["ok"] for r in results)
    write("data/discovery-history.json",history)
    write("data/status.json",{"schema_version":1,"last_attempt_at":NOW.isoformat(),"last_success_at":NOW.isoformat() if successes else None,"source_count":len(sources),"source_success_count":successes,"record_counts":counts,"source_results":results,"coverage_notice":"Selected official pages, not exhaustive. Linked PDF inspection only classifies leads; open registration and eligibility still require review.","automation":"GitHub Actions scheduled for 08:00 IST; execution can be delayed."})
    print(json.dumps({"sources_ok":successes,"sources_total":len(sources),"count":counts}))
    if not successes:sys.exit("No official pages successfully fetched")
if __name__=="__main__":main()
