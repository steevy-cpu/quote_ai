export type Screen = 'dashboard' | 'requests' | 'builder' | 'editor' | 'preview' | 'followups' | 'settings';

export type CustomerRequest = {
  id: string;
  customerName: string;
  customerEmail: string;
  subject: string;
  body: string;
  service: string;
  propertySize: string;
  received: string;
  status: 'New' | 'In review' | 'Drafted';
};

export type QuoteLineItem = {
  id: string;
  description: string;
  quantity: number;
  unit: string;
  unitPrice: number;
  source: 'sample-catalog' | 'manual';
};

export type Quote = {
  requestId: string | null;
  customerName: string;
  customerEmail: string;
  service: string;
  propertySize: string;
  scope: string;
  items: QuoteLineItem[];
  notes: string;
  reviewed: boolean;
  approved: boolean;
  lastSaved: string | null;
};

export type CompanyProfile = {
  name: string;
  email: string;
  phone: string;
  address: string;
};

export type WorkspaceData = {
  quote: Quote;
  company: CompanyProfile;
};
