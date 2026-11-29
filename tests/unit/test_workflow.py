import unittest
from decimal import Decimal
from app.agent import QuoteAgent, ProposalState, PricingQuote
from app.agent.adapters import DemoToolPorts, DemoIntentExtractor

FULL = dict(customer_name='Sam Customer',customer_contact='sam@example.com',
            service='Event photography',scope='4 hours',location='Miami, FL',target_date='December 2026')

class TestQuoteAgent(unittest.TestCase):
    def setUp(self):
        self.tools=DemoToolPorts(); self.a=QuoteAgent(tools=self.tools)

    def fill(self): self.a.intake_update(FULL)

    def draft(self):
        self.fill(); return self.a.prepare_draft()

    def test_clarification(self):
        self.assertIn('name',self.a.next_question().lower())
        self.a.intake_update({'customer_name':'Sam Customer'})
        self.assertIn('email', self.a.next_question().lower())
        self.assertEqual(self.tools.calls,[])

    def test_intent_extraction(self):
        self.a.handle_customer_message('name: Sam; email: sam@example.com',DemoIntentExtractor())
        self.assertEqual(self.a.intake.customer_name,'Sam')

    def test_all_required_fields(self):
        with self.assertRaises(ValueError): self.a.prepare_draft()
        self.assertEqual(self.tools.calls,[])

    def test_price_total(self):
        q=PricingQuote('USD',(('A','10.10'),('B','2.40')),'q')
        self.assertEqual(q.total,Decimal('12.50'))
        with self.assertRaises(ValueError):
            PricingQuote('USD',(('A','-2'),),'q').total

    def test_grounded_draft(self):
        p=self.draft()
        self.assertIn('DEMO-POLICY-1',p)
        self.assertIn('DEMO-QUOTE-001',p)
        self.assertIn('125.00 USD',p)
        self.assertEqual(self.a.state,ProposalState.DRAFTED)
        self.assertEqual(self.tools.calls,['price','rag'])

    def test_no_delivery_before_approval(self):
        self.draft()
        with self.assertRaises(PermissionError):self.a.request_delivery()
        self.assertNotIn('delivery',self.tools.calls)

    def test_wrong_hash_rejected(self):
        self.draft()
        with self.assertRaises(ValueError):
            self.a.business_decision(approver='Manager',approved=True,reviewed_sha256='bad')
        self.assertEqual(self.a.state,ProposalState.DRAFTED)

    def test_customer_cannot_approve(self):
        self.draft()
        with self.assertRaises(ValueError):
            self.a.business_decision(approver='Sam Customer',approved=True,
                                     reviewed_sha256=self.a.draft_sha256)

    def test_rejection_blocks_delivery(self):
        self.draft()
        self.a.business_decision(approver='Manager',approved=False,reviewed_sha256=self.a.draft_sha256)
        with self.assertRaises(PermissionError): self.a.request_delivery()

    def test_approved_delivery_only_once(self):
        self.draft()
        self.a.business_decision(approver='Manager',approved=True,reviewed_sha256=self.a.draft_sha256)
        self.assertIn('DEMO-DELIVERY',self.a.request_delivery())
        self.assertEqual(self.a.state,ProposalState.DELIVERY_REQUESTED)
        with self.assertRaises(PermissionError): self.a.request_delivery()
        self.assertEqual(self.tools.calls.count('delivery'),1)

    def test_input_validation(self):
        with self.assertRaises(ValueError):self.a.intake_update({'customer_contact':'notanemail'})
        with self.assertRaises(ValueError):self.a.intake_update({'approve':'yes'})

if __name__=='__main__':unittest.main()
