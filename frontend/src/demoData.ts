import type { CompanyProfile, CustomerRequest, Quote, WorkspaceData } from './types';

/** Synthetic examples for UI testing only. These are NOT verified business rates. */
export const DEMO_REQUESTS: CustomerRequest[] = [
  {
    id: 'REQ-1024', customerName: 'Emily Carter', customerEmail: 'emily.carter@example.com',
    subject: 'Landscaping for a 2,500 sq. ft. property',
    body: 'Hello, I need landscaping for a 2,500 sq. ft. property. Could you send a quote and a proposed timeline?',
    service: 'Landscaping', propertySize: '2500', received: 'Today, 9:42 AM', status: 'New',
  },
  {
    id: 'REQ-1023', customerName: 'Michael Reed', customerEmail: 'm.reed@example.com',
    subject: 'Office painting estimate',
    body: 'Please provide a proposal for interior painting of our office. The area is approximately 1,100 sq. ft.',
    service: 'Painting', propertySize: '1100', received: 'Yesterday', status: 'In review',
  },
  {
    id: 'REQ-1022', customerName: 'Sophia Martin', customerEmail: 'sophia.m@example.com',
    subject: 'Commercial cleaning request',
    body: 'We need a quote for a one-time deep cleaning of a 1,800 sq. ft. commercial property.',
    service: 'Cleaning', propertySize: '1800', received: 'Nov 11', status: 'New',
  },
];

export const SAMPLE_RATES: Record<string, { label: string; unit: string; unitPrice: number; sourceId: string }> = {
  Landscaping: { label: 'Landscaping service', unit: 'sq. ft.', unitPrice: 0.35, sourceId: 'DEMO-LAND-001' },
  Painting: { label: 'Interior painting', unit: 'sq. ft.', unitPrice: 1.75, sourceId: 'DEMO-PAINT-001' },
  Cleaning: { label: 'Deep cleaning', unit: 'sq. ft.', unitPrice: 0.22, sourceId: 'DEMO-CLEAN-001' },
};

export const INITIAL_COMPANY: CompanyProfile = {
  name: 'Greenview Services', email: 'hello@greenview.example', phone: '(555) 010-2400',
  address: '123 Demo Street · Sample City, USA',
};

export const EMPTY_QUOTE: Quote = {
  requestId: null, customerName: '', customerEmail: '', service: 'Landscaping', propertySize: '',
  scope: '', items: [], notes: 'Pricing and schedule are subject to final site inspection and written acceptance.',
  reviewed: false, approved: false, lastSaved: null,
};

export const INITIAL_WORKSPACE: WorkspaceData = { quote: EMPTY_QUOTE, company: INITIAL_COMPANY };

export const MONEY = (value: number) => new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(value);
export const SUM = (quote: Quote) => quote.items.reduce((total, item) => total + item.quantity * item.unitPrice, 0);
export const isEmail = (value: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value.trim());

export function formErrors(quote: Quote): string[] {
  const errors: string[] = [];
  if (!quote.customerName.trim()) errors.push('Customer name is required.');
  if (!isEmail(quote.customerEmail)) errors.push('Enter a valid customer email.');
  if (!quote.service.trim()) errors.push('Select a service.');
  if (!Number.isFinite(Number(quote.propertySize)) || Number(quote.propertySize) <= 0) errors.push('Property size must be greater than zero.');
  if (!quote.scope.trim()) errors.push('Describe the specific work to be quoted.');
  return errors;
}
