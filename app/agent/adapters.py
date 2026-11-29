"""Explicit adapters separating Vanessa's orchestration from team interfaces.

Replace DemoToolPorts with an implementation backed by Jorge's verified MCP
contracts and Steeve's verified RAG API. Do not guess production function names.
"""
from __future__ import annotations
from dataclasses import dataclass
from .workflow import Evidence, PricingQuote, Intake

class DemoToolPorts:
    """In-memory test doubles only; **not** real company prices, RAG or delivery."""
    def __init__(self):
        self.calls = []
        self.deliveries = []

    def retrieve_company_evidence(self, query: str) -> list[Evidence]:
        self.calls.append('rag')
        return [Evidence(source_id='DEMO-POLICY-1', title='Sample service policy',
            text='Example company permits proposals subject to final review; sample language only.',
            citation_url=None)]

    def request_pricing(self, intake: Intake) -> PricingQuote:
        self.calls.append('price')
        return PricingQuote(currency='USD', quote_id='DEMO-QUOTE-001',
            line_items=(('Demo service estimate (NOT REAL PRICING)', '125.00'),),
            assumptions=('Demo price only; replace with Jorge backend pricing tool.',))

    def request_delivery(self, proposal: str, customer_contact: str, approval_id: str) -> str:
        self.calls.append('delivery')
        self.deliveries.append({'contact': customer_contact, 'approval_id': approval_id})
        return 'DEMO-DELIVERY-REQUEST-001'

class DemoIntentExtractor:
    """Simple deliberately limited example; real extraction adapter can use an LLM."""
    def extract(self, customer_message: str, current: Intake) -> dict[str,str]:
        # Explicit 'field: value' syntax is deterministic and easy to test.
        names = {'name':'customer_name','email':'customer_contact','service':'service',
                 'scope':'scope','location':'location','date':'target_date'}
        out = {}
        for part in customer_message.split(';'):
            if ':' in part:
                key, value = part.split(':',1)
                field = names.get(key.strip().lower())
                if field: out[field] = value.strip()
        return out
