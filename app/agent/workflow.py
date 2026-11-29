"""QuoteAI agentic orchestration (Vanessa's component).

External tool interfaces are intentionally abstract until Jorge/Steeve contracts
are verified. No data in this module is sent externally on its own.
"""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from enum import Enum
from hashlib import sha256
from typing import Protocol, Optional, runtime_checkable
import json, re, secrets

class ProposalState(str, Enum):
    COLLECTING = 'collecting_requirements'
    PRICING = 'awaiting_pricing'
    DRAFTED = 'draft_ready_for_review'
    APPROVED = 'business_approved'
    REJECTED = 'business_rejected'
    DELIVERY_REQUESTED = 'delivery_requested'

@dataclass
class Intake:
    customer_name: Optional[str] = None
    customer_contact: Optional[str] = None
    service: Optional[str] = None
    scope: Optional[str] = None
    location: Optional[str] = None
    target_date: Optional[str] = None
    # Optional structured choices; model may fill if validated.
    notes: str = ''
    quantity: Optional[str] = None
    property_area_sq_ft: Optional[str] = None  # Unconfirmed lot area, separate from pricing quantity.

@dataclass(frozen=True)
class Evidence:
    source_id: str
    title: str
    text: str
    citation_url: Optional[str] = None

@dataclass(frozen=True)
class PricingQuote:
    currency: str
    line_items: tuple[tuple[str, str], ...]  # description, decimal amount as string
    quote_id: str
    assumptions: tuple[str, ...] = ()

    @property
    def total(self) -> Decimal:
        total = Decimal('0')
        for label, amount in self.line_items:
            if not label.strip(): raise ValueError('Empty pricing description')
            try: value = Decimal(amount)
            except InvalidOperation as exc: raise ValueError('Invalid price') from exc
            if not value.is_finite() or value < 0: raise ValueError('Invalid price')
            total += value
        return total.quantize(Decimal('0.01'))

class DraftPorts(Protocol):
    def retrieve_company_evidence(self, query: str) -> list[Evidence]: ...
    def request_pricing(self, intake: Intake) -> PricingQuote: ...

@runtime_checkable
class ToolPorts(DraftPorts, Protocol):
    """Ports for the original in-memory approval flow."""
    def request_delivery(self, proposal: str, customer_contact: str, approval_id: str) -> str: ...

class IntentExtractor(Protocol):
    """Optional natural-language parser or LLM should return only whitelisted fields."""
    def extract(self, customer_message: str, current: Intake) -> dict[str, str]: ...


class NoSupportingPassages(ValueError):
    """A successful evidence search returned no usable policy passages."""

SAFE_FIELDS = frozenset({'customer_name','customer_contact','service','scope','location','target_date','notes','quantity','property_area_sq_ft'})
REQUIRED_FIELDS = ('customer_name', 'customer_contact', 'service', 'scope', 'location', 'target_date')
QUESTIONS = {
    'customer_name':'What name should appear on the proposal?',
    'customer_contact':'What contact email should receive the approved proposal?',
    'service':'What service are you requesting?',
    'scope':'What work and approximate quantities should the proposal cover?',
    'location':'Where will the work take place?',
    'target_date':'When would you like the work performed?',
    'quantity':'What quantity should we quote for this service?',
}

@dataclass
class QuoteAgent:
    tools: DraftPorts
    request_id: str = field(default_factory=lambda: 'REQ-' + secrets.token_hex(5).upper())
    intake: Intake = field(default_factory=Intake)
    state: ProposalState = ProposalState.COLLECTING
    evidence: list[Evidence] = field(default_factory=list)
    pricing: Optional[PricingQuote] = None
    proposal: str = ''
    draft_sha256: str = ''
    approval_id: Optional[str] = None
    approver: Optional[str] = None
    events: list[dict] = field(default_factory=list)
    required_fields: tuple[str, ...] = REQUIRED_FIELDS

    def _log(self, action: str, **details):
        self.events.append({'event':action, 'utc':datetime.now(timezone.utc).isoformat(), **details})

    def missing(self) -> list[str]:
        return [name for name in self.required_fields if not getattr(self.intake, name)]

    def next_question(self) -> Optional[str]:
        missing = self.missing()
        return QUESTIONS[missing[0]] if missing else None

    def intake_update(self, answers: dict[str,str]):
        if self.state != ProposalState.COLLECTING:
            raise ValueError('Cannot modify intake after drafting; start a new revision.')
        for key, raw in answers.items():
            if key not in SAFE_FIELDS: raise ValueError(f'Unknown field: {key}')
            value = str(raw).strip()
            if len(value) > 2500: raise ValueError('Field too long')
            if key == 'customer_contact' and value and not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', value):
                raise ValueError('Enter a valid email address')
            if key in ('notes', 'property_area_sq_ft'):
                setattr(self.intake, key, value)
            elif value:
                setattr(self.intake, key, value)
        self._log('intake_updated', fields=sorted(answers))
        return self.next_question()

    def handle_customer_message(self, message: str, extractor: IntentExtractor) -> Optional[str]:
        """Agentic interpretation via injected structured extraction model."""
        if self.state != ProposalState.COLLECTING: raise ValueError('Not accepting more intake')
        fields = extractor.extract(message, self.intake)
        if not isinstance(fields, dict): raise ValueError('Extractor returned invalid data')
        self.intake_update(fields)
        return self.next_question()

    def prepare_draft(self, *, evidence_query: Optional[str] = None) -> str:
        """No pricing/delivery actions until requirements are complete; ground copy in evidence."""
        if self.state != ProposalState.COLLECTING: raise ValueError('Draft already processed')
        if self.missing(): raise ValueError(f'Missing required information: {", ".join(self.missing())}')
        self.state = ProposalState.PRICING
        self._log('pricing_requested')
        try:
            # Backend handles authoritative pricing; never hallucinate a price from retrieved prose.
            price = self.tools.request_pricing(self.intake)
            _ = price.total  # validate decimal pricing
            if not price.quote_id.strip() or not price.currency.strip() or not price.line_items:
                raise ValueError('Incomplete pricing result')
            evidence = self.tools.retrieve_company_evidence(
                evidence_query or f'{self.intake.service} {self.intake.scope} policies terms conditions capabilities'
            )
            if not evidence:
                raise NoSupportingPassages('No company evidence available; proposal cannot be grounded')
            valid = []
            for item in evidence[:6]:
                if item.source_id.strip() and item.title.strip() and item.text.strip():
                    valid.append(item)
            if not valid: raise ValueError('Retrieved evidence has no usable sources')
            self.pricing = price
            self.evidence = valid
            self.proposal = self._build_proposal()
            self.draft_sha256 = sha256(self.proposal.encode('utf-8')).hexdigest()
            self.state = ProposalState.DRAFTED
            self._log('draft_created', draft_sha256=self.draft_sha256, quote_id=price.quote_id,
                      source_ids=[e.source_id for e in valid])
            return self.proposal
        except Exception:
            self.state = ProposalState.COLLECTING
            self._log('draft_failed')
            raise

    def _build_proposal(self) -> str:
        assert self.pricing
        p = self.pricing
        item_lines = '\n'.join(f'- {label}: {Decimal(value):.2f} {p.currency}' for label,value in p.line_items)
        source_lines = '\n'.join(f'[{idx}] {e.title} (ID: {e.source_id})' +
                                 (f' — {e.citation_url}' if e.citation_url else '')
                                 + f'\n    Supporting note: {e.text[:300]}'
                                 for idx,e in enumerate(self.evidence,1))
        assumptions = '\n'.join(f'- {x}' for x in p.assumptions) or '- None supplied by pricing tool'
        return (f'# QuoteAI — Draft Proposal (NOT APPROVED)\n\n'
                f'Request: {self.request_id}\nCustomer: {self.intake.customer_name}\n'
                f'Contact: {self.intake.customer_contact}\nService: {self.intake.service}\n'
                f'Scope: {self.intake.scope}\nLocation: {self.intake.location}\n'
                f'Requested date: {self.intake.target_date}\n\n'
                f'## Pricing (authoritative backend quote: {p.quote_id})\n{item_lines}\n'
                f'**Total: {p.total:.2f} {p.currency}**\n\n'
                f'## Pricing assumptions\n{assumptions}\n\n'
                f'## Company knowledge supporting the proposal (RAG citations)\n{source_lines}\n\n'
                'This is a draft. No work, delivery, or customer contact is authorized. '
                'A business representative must review and approve this exact draft before delivery is requested.\n')

    def business_decision(self, *, approver: str, approved: bool,
                          reviewed_sha256: str, reviewer_notes: str = ''):
        if self.state != ProposalState.DRAFTED: raise ValueError('No draft waiting for approval')
        if reviewed_sha256 != self.draft_sha256:
            raise ValueError('Draft changed after review; approval denied')
        if not approver.strip(): raise ValueError('Named business approver is required')
        if approver.strip().lower() == self.intake.customer_name.strip().lower():
            raise ValueError('Customer cannot approve on behalf of the business')
        self.approver = approver.strip()
        self.state = ProposalState.APPROVED if approved else ProposalState.REJECTED
        self.approval_id = ('APR-'+secrets.token_hex(6).upper()) if approved else None
        self._log('business_decision', approved=approved, approver=self.approver,
                  reviewed_sha256=reviewed_sha256, notes=reviewer_notes[:500], approval_id=self.approval_id)

    def request_delivery(self) -> str:
        if self.state != ProposalState.APPROVED or not self.approval_id:
            raise PermissionError('Business approval is required before requesting delivery')
        # Tool call occurs ONLY after explicit approval of exact draft.
        if not isinstance(self.tools, ToolPorts):
            raise ValueError('Use the stored proposal version for delivery.')
        ticket = self.tools.request_delivery(self.proposal, self.intake.customer_contact, self.approval_id)
        if not ticket: raise ValueError('Delivery tool returned no request identifier')
        self.state = ProposalState.DELIVERY_REQUESTED
        self._log('delivery_requested', delivery_id=ticket)
        return ticket

    def to_dict(self) -> dict:
        return {
            'request_id': self.request_id, 'intake':asdict(self.intake), 'state':self.state.value,
            'proposal':self.proposal, 'draft_sha256':self.draft_sha256,
            'evidence':[asdict(e) for e in self.evidence],
            'pricing':asdict(self.pricing) if self.pricing else None,
            'approval_id':self.approval_id,'approver':self.approver,'events':self.events,
        }
