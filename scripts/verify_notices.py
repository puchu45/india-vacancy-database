#!/usr/bin/env python3
"""Conservative official-notice detail extraction.

This stage DOES NOT auto-certify personal eligibility. Every extracted value
contains a supporting text excerpt; uncertain values remain null.
"""
import json
import re
import ssl
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from concurrent.futures import ThreadPoolExecutor, as_completed
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1]
TODAY=datetime.now(ZoneInfo("Asia/Kolkata")).date()
DATE_REGEX=re.compile(r"\b([0-3]?\d)[-/ .]([01]?\d)[-/ .](20\d{2})\b")
MONTH_REGEX=re.compile(r"\b([0-3]?\d)\s+(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s*,?\s*(20\d{2})\b",re.I)
END_LABEL=re.compile(r"(?:last date|closing date|application deadline|last date of registration|online application closes|last date for submitting|last date to apply|last date for online application|registration end)",re.I)
START_LABEL=re.compile(r"(?:application opens?|opening date|start date|commencement of online application|online registration starts?)",re.I)
DEGREE=re.compile(r"\b(?:b\.?\s*tech|b\.?\s*e\.?|information technology|computer science|computer application|bachelor'?s? degree|graduation|matriculation|10th pass|gnm|general nursing|nursing and midwifery|b\.?\s*sc\.?\s*nursing|state nursing council)\b",re.I)
FEE=re.compile(r"(?:application|examination|registration)\s*fee.{0,90}(?:₹|rs\.?|inr)\s*[\d,]+",re.I)
SALARY=re.compile(r"(?:pay scale|pay level|salary|remuneration|consolidated pay).{0,100}",re.I)
SEATS=re.compile(r"(?:vacancies|posts|total seats|no\. of posts|number of posts).{0,75}",re.I)
UR=re.compile(r"\b(?:unreserved|general\s*category|UR)\b.{0,65}",re.I)
AGE=re.compile(r"(?:age limit|upper age|minimum age|maximum age).{0,90}",re.I)
MEDICAL=re.compile(r"(?:colour vision|color vision|height|medical fitness|visual acuity|physical standards).{0,100}",re.I)
END_NEGATIVE=re.compile(r"(?:previous|earlier|old|extended from|result|correction|corrigendum)",re.I)
MAX_BYTES=4_000_000
def read(name,default):
    try:return json.loads((ROOT/name).read_text(encoding="utf-8"))
    except (OSError,ValueError):return default
def save(name,data):
    p=ROOT/name;p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def trusted_url(url):
    if not isinstance(url,str) or not url.startswith("https://"):return False
    u=urlparse(url)
    h=(u.hostname or "").lower()
    return bool(h) and not h in ("localhost","127.0.0.1") and not h.endswith(".local") and not u.username and not u.password
def normalize(s):return " ".join(s.split())[:350]
def is_listing_page(url):
    path=urlparse(url).path.lower().rstrip("/")
    return path.endswith(("/index.aspx","/notification.aspx","/notifications","/recruitment","/vacancies","/career","/careers")) or path in ("","/")
def fetch_document(url):
    if not trusted_url(url):raise ValueError("unsafe or missing notice URL")
    req=Request(url,headers={"User-Agent":"Mozilla/5.0 (compatible; IndiaVacancyNoticeVerifier/1.0)","Accept":"application/pdf,text/html"})
    with urlopen(req,timeout=15,context=ssl.create_default_context()) as response:
        final=response.geturl()
        if not trusted_url(final):raise ValueError("unsafe redirect")
        raw=response.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:raise ValueError("document exceeds extraction limit")
        content_type=response.headers.get("Content-Type","").lower()
    is_pdf=raw.startswith(b"%PDF") or "application/pdf" in content_type
    if is_pdf:
        from pypdf import PdfReader
        pdf=PdfReader(BytesIO(raw),strict=False)
        pages=[]
        for page in pdf.pages[:25]:
            try:pages.append(page.extract_text(extraction_mode="layout") or "")
            except Exception:pages.append("")
        text="\n".join(pages)
        return text[:200000], "pdf",len(pdf.pages)
    if "html" in content_type:
        from bs4 import BeautifulSoup
        soup=BeautifulSoup(raw,"html.parser")
        for tag in soup(["script","style","nav","footer"]):tag.decompose()
        return soup.get_text("\n",strip=True)[:120000],"html",1
    raise ValueError("not a supported official HTML/PDF notice")
def date_from_line(line):
    for m in DATE_REGEX.finditer(line):
        try:
            d=date(int(m.group(3)),int(m.group(2)),int(m.group(1)))
            if 2026<=d.year<=2030:return d.isoformat()
        except ValueError:pass
    for m in MONTH_REGEX.finditer(line):
        try:
            mon=datetime.strptime(m.group(2)[:3].title(),"%b").month
            d=date(int(m.group(3)),mon,int(m.group(1)))
            if 2026<=d.year<=2030:return d.isoformat()
        except ValueError:pass
    return None
def field(lines,pattern):
    for index,line in enumerate(lines):
        if pattern.search(line):
            excerpt=normalize(" ".join(lines[index:index+2]))
            if excerpt:return {"value":excerpt,"evidence":excerpt,"line":index+1}
    return None
def extract(text):
    lines=[normalize(s) for s in text.splitlines()]
    lines=[line for line in lines if line]
    fields={}
    for key,rx in [("education",DEGREE),("fees",FEE),("salary",SALARY),("seats",SEATS),("ur_seats",UR),("age",AGE),("medical",MEDICAL)]:
        matched=field(lines,rx)
        if matched:fields[key]=matched
    dates=[]
    for i,line in enumerate(lines):
        if END_LABEL.search(line) and not END_NEGATIVE.search(line):
            block=" ".join(lines[i:i+3])
            dt=date_from_line(block)
            if dt:dates.append({"value":dt,"evidence":normalize(block),"line":i+1})
    # A deadline is a candidate when multiple dates appear; do not silently
    # replace a manually verified deadline or assert the portal is open.
    if len({d["value"] for d in dates})==1:
        fields["deadline_candidate"]=dates[0]
    elif dates:fields["deadline_candidates"]=dates[:8]
    return fields
def inspect(job):
    if job.get("verification")=="verified":return job,{"id":job.get("id"),"outcome":"already_reviewed"}
    url=job.get("notice_url")
    if not url or not trusted_url(url):return job,{"id":job.get("id"),"outcome":"no_official_notice_url"}
    if is_listing_page(url):
        job["extraction_status"]="needs_post_specific_notice_url"
        return job,{"id":job.get("id"),"outcome":"needs_post_specific_notice_url"}
    try:
        text,doc_type,pages=fetch_document(url)
        extracted=extract(text)
        job["extracted_fields"]=extracted
        job["extraction_status"]="fields_found" if extracted else "no_fields_found"
        job["extraction_checked_at"]=TODAY.isoformat()
        job["extraction_document_type"]=doc_type
        job["extraction_pages_read"]=min(25,pages)
        job["verification"]="needs_review"
        job["is_open_confirmed"]=False
        # Dates found in a generic recruitment page are only candidates.
        # Never convert them into an official closing date automatically.
        job["eligibility_review_required"]=True
        return job,{"id":job.get("id"),"outcome":job["extraction_status"],"fields":list(extracted)}
    except Exception as ex:
        job["extraction_status"]="fetch_failed"
        job["extraction_error"]=str(ex)[:150]
        job["extraction_checked_at"]=TODAY.isoformat()
        return job,{"id":job.get("id"),"outcome":"fetch_failed","error":str(ex)[:150]}
def main():
    results=[]
    for target in ("iti","nursing"):
        path="data/"+target+".json"
        doc=read(path,{"vacancies":[]})
        jobs=doc.get("vacancies",[])
        pending=[(i,j) for i,j in enumerate(jobs) if j.get("verification")!="verified"]
        with ThreadPoolExecutor(max_workers=5) as pool:
            futures={pool.submit(inspect,j.copy()):i for i,j in pending}
            for fut in as_completed(futures):
                i=futures[fut]
                jobs[i],result=fut.result()
                results.append({"target":target,**result})
        doc["vacancies"]=jobs
        save(path,doc)
    summary={"checked_at":datetime.now(ZoneInfo("Asia/Kolkata")).isoformat(),"outcomes":results,
             "policy":"Extracted fields are evidence candidates. Personal eligibility and open registration remain unverified until independently reviewed against the post-specific official notice."}
    save("data/verification-report.json",summary)
    print(json.dumps({"attempts":len(results),"outcomes":{k:sum(r["outcome"]==k for r in results) for k in set(r["outcome"] for r in results)}}))
if __name__=="__main__":main()
