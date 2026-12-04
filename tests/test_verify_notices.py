import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "scripts"))
import verify_notices as v

class EvidenceExtractionTests(unittest.TestCase):
    def test_dated_notice_excerpt_not_verified(self):
        body="""Official Recruitment Notice
Staff Nurse, GNM and State Nursing Council registration mandatory
Last date for submitting application: 17 December 2026
Age limit: 21 to 40 years
Application fee Rs 100 for general candidates
Pay scale Level 7
UR 4 vacancies
"""
        fields=v.extract(body)
        self.assertEqual(fields["deadline_candidate"]["value"],"2026-12-17")
        self.assertIn("GNM",fields["education"]["evidence"])
        self.assertIn("Rs 100",fields["fees"]["evidence"])

    def test_ambiguous_deadline_does_not_choose_one(self):
        fields=v.extract("Closing date 10 Dec 2026\nLast date 15 Dec 2026")
        self.assertNotIn("deadline_candidate",fields)
        self.assertIn("deadline_candidates",fields)

    def test_bad_date_not_accepted(self):
        fields=v.extract("Last date 31 Feb 2027")
        self.assertNotIn("deadline_candidate",fields)

    def test_generic_portal_not_a_post_notice(self):
        job={"id":"x","verification":"needs_review","notice_url":"https://hr.wbhealth.gov.in/Index.aspx"}
        updated, result=v.inspect(job)
        self.assertEqual(result["outcome"],"needs_post_specific_notice_url")
        self.assertNotIn("extracted_fields",updated)

    def test_previous_verified_details_not_modified(self):
        job={"id":"y","verification":"verified","notice_url":"https://example.gov.in/a.pdf","seats":10}
        updated, result=v.inspect(job)
        self.assertEqual(result["outcome"],"already_reviewed")
        self.assertEqual(updated,job)

if __name__=="__main__":unittest.main()
