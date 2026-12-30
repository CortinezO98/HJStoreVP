from datetime import date, datetime, timedelta, timezone
import unittest
from verify_container_os import (AuditError, parse_pins, verify_inventory, summarize,
                                 db_age, check_support)

IDENT="sha256:"+"a"*64
PINS="pip==26.2\n"+"\n".join(f"pkg{i}==1.0" for i in range(24))

def report(vulns=None,eol=False):
    return {"ArtifactType":"container_image","SchemaVersion":2,
            "Metadata":{"ImageID":IDENT,"OS":{"Family":"alpine","Name":"3.25.1","EOSL":eol}},
            "Results":[{"Class":"os-pkgs","Type":"alpine","Packages":[{"Name":k,"Version":"1"}
            for k in ("musl","busybox","alpine-baselayout")],"Vulnerabilities":vulns}]}

def issue(sev="HIGH"):
    return {"VulnerabilityID":"CVE-TEST","PkgName":"busybox","InstalledVersion":"1",
            "Severity":sev,"FixedVersion":"2"}

class GateTests(unittest.TestCase):
    def test_clean(self): self.assertEqual(summarize(report(),IDENT,0,"alpine")["findings"],[])
    def test_each_severity_blocks(self):
        for sev in ("CRITICAL","HIGH","MEDIUM","LOW","UNKNOWN"):
            self.assertEqual(len(summarize(report([issue(sev)]),IDENT,11,"alpine")["findings"]),1)
    def test_unfixed_blocks(self):
        v=issue();v["FixedVersion"]=""
        self.assertTrue(summarize(report([v]),IDENT,11,"alpine")["findings"])
    def test_eol(self): self.assertTrue(summarize(report(eol=True),IDENT,12,"alpine")["eol"])
    def test_zero_code_with_vuln(self):
        with self.assertRaises(AuditError): summarize(report([issue()]),IDENT,0,"alpine")
    def test_bad_code(self):
        with self.assertRaises(AuditError): summarize(report(),IDENT,2,"alpine")
    def test_wrong_image(self):
        with self.assertRaises(AuditError): summarize(report(),"wrong",0,"alpine")
    def test_missing_packages(self):
        d=report(); d["Results"][0]["Packages"]=[]
        with self.assertRaises(AuditError): summarize(d,IDENT,0,"alpine")
    def test_malformed_vulns(self):
        with self.assertRaises(AuditError): summarize(report({}),IDENT,0,"alpine")
    def test_inventory_match(self):
        self.assertEqual(verify_inventory(PINS,parse_pins("# comment\n"+PINS,True)),25)
    def test_inventory_changed(self):
        with self.assertRaises(AuditError): verify_inventory(PINS.replace("pkg0==1.0","pkg0==2"),parse_pins(PINS))
    def test_inventory_extra(self):
        with self.assertRaises(AuditError): verify_inventory(PINS+"\nextra==1",parse_pins(PINS))
    def test_inventory_missing(self):
        with self.assertRaises(AuditError): verify_inventory(PINS.replace("pkg0==1.0\n",""),parse_pins(PINS))
    def test_inventory_duplicate(self):
        with self.assertRaises(AuditError): parse_pins(PINS+"\nPIP==26.2")
    def test_inventory_unpinned(self):
        with self.assertRaises(AuditError): parse_pins(PINS+"\nabc>=2")
    def test_db_fresh(self):
        now=datetime(2026,12,29,tzinfo=timezone.utc)
        d={"Version":2,"UpdatedAt":(now-timedelta(hours=1)).isoformat(),"DownloadedAt":now.isoformat(),"NextUpdate":(now+timedelta(hours=3)).isoformat()}
        self.assertTrue(db_age(d,now))
        d["UpdatedAt"]=(now-timedelta(hours=49)).isoformat()
        with self.assertRaises(AuditError): db_age(d,now)
    def test_support(self):
        check_support("3.25.1",date(2026,12,29))
        for v,day in [("3.24.2",date(2026,12,29)),("3.25.1",date(2027,5,1))]:
            with self.assertRaises(AuditError): check_support(v,day)

if __name__=="__main__": unittest.main()
