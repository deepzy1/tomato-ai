import React, { useState, useMemo, useRef, useEffect } from 'react';
import {
  LayoutDashboard,
  Terminal,
  Server,
  Database,
  Users,
  Key,
  Wallet,
  FileText,
  FlaskConical,
  Bot,
  Activity,
  HeartPulse,
  Shield,
  ClipboardList,
  Settings,
  Search,
  Bell,
  HelpCircle,
  LogOut,
  Plus,
  Copy,
  Check,
  X,
  AlertTriangle,
  CheckCircle2,
  XCircle,
  RefreshCw,
  Play,
  ChevronRight,
  Trash2,
  RotateCcw,
  Layers,
  ArrowRight,
  Clock,
  Filter,
  Eye,
  EyeOff,
  Menu,
  Code2,
  Sparkles,
  Zap,
  Lock,
  Send,
  Info,
  GitBranch,
  BarChart3,
  Cpu,
  Sliders
} from 'lucide-react';
import {
  ResponsiveContainer,
  LineChart,
  Line,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend
} from 'recharts';

// ============================================================================
// DESIGN TOKENS & CONSTANTS
// Strict White Enterprise Theme (Shopify Admin / Stripe / Odoo / Linear Light)
// Primary Brand: Tomato Red (#D93636)
// ============================================================================

const COLORS = {
  brand: '#D93636',
  brandHover: '#B92C2C',
  brandLight: '#FFF1F1',
  textMain: '#252525',
  textSecondary: '#737373',
  border: '#E8E8E8',
  bgMain: '#FFFFFF',
  bgSecondary: '#F7F7F7',
  success: '#16803C',
  warning: '#D97706',
  error: '#DC2626',
  info: '#2563EB'
};

// ============================================================================
// INITIAL DEMONSTRATION DATA (Clearly labeled as Blueprint / Mock Data)
// ============================================================================

const INITIAL_TEAMS = [
  {
    id: 'tm_cs_01',
    name: 'Customer Support',
    description: 'Order tracking, refund resolution agent, and customer ticket triage.',
    owner: 'Priya Nair',
    apiKeysCount: 4,
    requests: 485000,
    tokens: 12400000,
    monthlyBudgetInr: 20000,
    currentSpendInr: 12400,
    rpm: 300,
    tokenBudget: 20000000,
    policy: 'FASTEST',
    blockedTopics: ['gambling', 'unapproved_financial_advice', 'competitor_pricing'],
    status: 'Active'
  },
  {
    id: 'tm_sa_02',
    name: 'Sales Automation',
    description: 'Lead qualification, email drafting, and CRM enrichment workflows.',
    owner: 'Rohan Mehta',
    apiKeysCount: 3,
    requests: 320000,
    tokens: 8200000,
    monthlyBudgetInr: 20000,
    currentSpendInr: 8200,
    rpm: 200,
    tokenBudget: 18000000,
    policy: 'CHEAPEST',
    blockedTopics: ['gambling', 'violence'],
    status: 'Active'
  },
  {
    id: 'tm_mk_03',
    name: 'Marketing',
    description: 'Campaign copy generation, localization, and SEO summaries.',
    owner: 'Ananya Iyer',
    apiKeysCount: 2,
    requests: 270000,
    tokens: 6800000,
    monthlyBudgetInr: 10000,
    currentSpendInr: 6800,
    rpm: 150,
    tokenBudget: 10000000,
    policy: 'BEST_QUALITY',
    blockedTopics: ['violence', 'political_endorsement'],
    status: 'Active'
  },
  {
    id: 'tm_en_04',
    name: 'Engineering',
    description: 'PR summaries, incident postmortems, and internal docs search.',
    owner: 'Vikram Deshmukh',
    apiKeysCount: 5,
    requests: 210000,
    tokens: 5100000,
    monthlyBudgetInr: 15000,
    currentSpendInr: 5100,
    rpm: 250,
    tokenBudget: 15000000,
    policy: 'BEST_QUALITY',
    blockedTopics: ['gambling'],
    status: 'Active'
  },
  {
    id: 'tm_op_05',
    name: 'Operations',
    description: 'Warehouse anomaly alerts, SLA routing, and vendor communications.',
    owner: 'Siddharth Rao',
    apiKeysCount: 2,
    requests: 180000,
    tokens: 4200000,
    monthlyBudgetInr: 5000,
    currentSpendInr: 4200,
    rpm: 120,
    tokenBudget: 5000000,
    policy: 'CHEAPEST',
    blockedTopics: ['gambling', 'violence'],
    status: 'Near Limit'
  },
  {
    id: 'tm_fn_06',
    name: 'Finance',
    description: 'Invoice extraction, expense categorization, and compliance checks.',
    owner: 'Meera Krishnan',
    apiKeysCount: 2,
    requests: 95000,
    tokens: 2100000,
    monthlyBudgetInr: 8000,
    currentSpendInr: 2450,
    rpm: 80,
    tokenBudget: 8000000,
    policy: 'BEST_QUALITY',
    blockedTopics: ['unapproved_financial_advice', 'gambling'],
    status: 'Active'
  },
  {
    id: 'tm_hr_07',
    name: 'HR Automation',
    description: 'Policy Q&A assistant and candidate interview scheduling summaries.',
    owner: 'Kabir Sharma',
    apiKeysCount: 1,
    requests: 42000,
    tokens: 920000,
    monthlyBudgetInr: 4000,
    currentSpendInr: 4120,
    rpm: 60,
    tokenBudget: 1000000,
    policy: 'CHEAPEST',
    blockedTopics: ['violence', 'personal_medical_advice'],
    status: 'Suspended'
  }
];

const INITIAL_API_KEYS = [
  {
    id: 'key_1',
    name: 'Refund Agent Production',
    teamId: 'tm_cs_01',
    teamName: 'Customer Support',
    prefix: 'tomato_live_••••••••••9x2a',
    createdAt: '2026-11-12',
    lastUsed: '2 mins ago',
    requests: 312450,
    rpmLimit: 300,
    status: 'Active'
  },
  {
    id: 'key_2',
    name: 'CRM Enrichment Worker',
    teamId: 'tm_sa_02',
    teamName: 'Sales Automation',
    prefix: 'tomato_live_••••••••••4k8m',
    createdAt: '2026-11-18',
    lastUsed: '14 mins ago',
    requests: 198200,
    rpmLimit: 200,
    status: 'Active'
  },
  {
    id: 'key_3',
    name: 'Marketing Copy Studio',
    teamId: 'tm_mk_03',
    teamName: 'Marketing',
    prefix: 'tomato_live_••••••••••7p1q',
    createdAt: '2026-12-01',
    lastUsed: '1 hr ago',
    requests: 145800,
    rpmLimit: 150,
    status: 'Active'
  },
  {
    id: 'key_4',
    name: 'PR Bot CI Runner',
    teamId: 'tm_en_04',
    teamName: 'Engineering',
    prefix: 'tomato_live_••••••••••2v9c',
    createdAt: '2026-12-04',
    lastUsed: '5 mins ago',
    requests: 88400,
    rpmLimit: 250,
    status: 'Active'
  },
  {
    id: 'key_5',
    name: 'Legacy HR Bot (Old)',
    teamId: 'tm_hr_07',
    teamName: 'HR Automation',
    prefix: 'tomato_live_••••••••••1z0w',
    createdAt: '2026-10-20',
    lastUsed: '3 days ago',
    requests: 42000,
    rpmLimit: 60,
    status: 'Revoked'
  }
];

const INITIAL_PROMPTS = [
  {
    id: 'pr_refund',
    name: 'refund_resolution',
    description: 'Primary system prompt for the Tomato customer refund-resolution agent.',
    owner: 'Priya Nair',
    prodVersion: 'v3',
    updatedAt: '2026-12-21 14:20 IST',
    status: 'Production',
    variables: ['{{customer_name}}', '{{order_id}}', '{{refund_status}}'],
    versions: [
      {
        version: 'v1',
        summary: 'Initial prompt',
        createdAt: '2026-12-10',
        model: 'auto',
        temperature: 0.3,
        system:
          'You are a helpful support assistant for Tomato. Help customers with their refunds using order details.',
        userTemplate: 'Customer {{customer_name}} asks about order {{order_id}}.'
      },
      {
        version: 'v2',
        summary: 'Improved refund reasoning',
        createdAt: '2026-12-16',
        model: 'auto',
        temperature: 0.2,
        system:
          'You are a refund-resolution assistant for Tomato. Check order status via tools before responding. Do not approve refunds manually unless eligible.',
        userTemplate:
          'Customer {{customer_name}} inquired about order {{order_id}} (current status: {{refund_status}}).'
      },
      {
        version: 'v3',
        summary: 'Strict eligibility guardrails & concise tone',
        createdAt: '2026-12-21',
        model: 'auto',
        temperature: 0.1,
        system:
          'You are a professional refund-resolution assistant.\n\nUse supplied order information to help customers.\n\nNever promise a refund unless the order is eligible.\n\nExplain refund status clearly and politely without exposing internal system IDs.',
        userTemplate:
          'Customer: {{customer_name}}\nOrder ID: {{order_id}}\nCurrent Refund Status: {{refund_status}}\nAssist the customer accurately.'
      }
    ]
  },
  {
    id: 'pr_support',
    name: 'customer_support',
    description: 'General L1 support triage and FAQ resolution.',
    owner: 'Priya Nair',
    prodVersion: 'v2',
    updatedAt: '2026-12-19 10:05 IST',
    status: 'Production',
    variables: ['{{customer_name}}', '{{ticket_category}}'],
    versions: [
      {
        version: 'v1',
        summary: 'Basic FAQ responder',
        createdAt: '2026-12-02',
        model: 'gemini-2.0-flash',
        temperature: 0.4,
        system: 'Answer general Tomato customer questions concisely.',
        userTemplate: 'Category: {{ticket_category}} | User: {{customer_name}}'
      },
      {
        version: 'v2',
        summary: 'Added escalation rules',
        createdAt: '2026-12-19',
        model: 'auto',
        temperature: 0.2,
        system:
          'Answer Tomato customer support questions using verified policies. Escalate billing disputes over ₹5,000 to a human supervisor.',
        userTemplate: 'Category: {{ticket_category}} | User: {{customer_name}}'
      }
    ]
  },
  {
    id: 'pr_tracking',
    name: 'order_tracking',
    description: 'Formats courier tracking milestones into plain-language ETAs.',
    owner: 'Siddharth Rao',
    prodVersion: 'v1',
    updatedAt: '2026-12-15 18:40 IST',
    status: 'Production',
    variables: ['{{order_id}}', '{{eta_date}}'],
    versions: [
      {
        version: 'v1',
        summary: 'Initial ETA summary prompt',
        createdAt: '2026-12-15',
        model: 'gpt-4o-mini',
        temperature: 0.1,
        system: 'Summarize shipment tracking status clearly. Include expected delivery date.',
        userTemplate: 'Order {{order_id}}, ETA {{eta_date}}.'
      }
    ]
  },
  {
    id: 'pr_classifier',
    name: 'complaint_classifier',
    description: 'Strict JSON-schema classifier for incoming support tickets.',
    owner: 'Vikram Deshmukh',
    prodVersion: 'v2',
    updatedAt: '2026-12-20 11:15 IST',
    status: 'Production',
    variables: ['{{ticket_text}}'],
    versions: [
      {
        version: 'v1',
        summary: 'Basic 4-class taxonomy',
        createdAt: '2026-12-08',
        model: 'gemini-2.0-flash',
        temperature: 0.0,
        system: 'Classify the ticket into refund, delivery, billing, or other in JSON.',
        userTemplate: 'Ticket: {{ticket_text}}'
      },
      {
        version: 'v2',
        summary: 'Enforced urgency score & schema compliance',
        createdAt: '2026-12-20',
        model: 'auto',
        temperature: 0.0,
        system:
          'Return valid JSON matching {"category": string, "urgency": "low"|"medium"|"high", "requires_human": boolean}.',
        userTemplate: 'Ticket: {{ticket_text}}'
      }
    ]
  },
  {
    id: 'pr_sales',
    name: 'sales_assistant',
    description: 'Outbound follow-up drafting for enterprise prospects.',
    owner: 'Rohan Mehta',
    prodVersion: 'v1',
    updatedAt: '2026-12-18 16:30 IST',
    status: 'Draft',
    variables: ['{{prospect_name}}', '{{company}}'],
    versions: [
      {
        version: 'v1',
        summary: 'Initial enterprise outreach template',
        createdAt: '2026-12-18',
        model: 'gpt-4o',
        temperature: 0.5,
        system: 'Draft concise, professional B2B follow-ups without hype.',
        userTemplate: 'Prospect: {{prospect_name}} at {{company}}.'
      }
    ]
  }
];

const INITIAL_TRACES = [
  {
    id: 'tr_9081a',
    timestamp: '2026-12-22 21:44:12',
    team: 'Customer Support',
    model: 'gpt-4o-mini',
    requestedModel: 'auto',
    provider: 'openai',
    inputTokens: 412,
    outputTokens: 128,
    costInr: 0.06,
    latencyMs: 742,
    gatewayOverheadMs: 18,
    cache: 'MISS',
    fallback: false,
    fallbackReason: null,
    status: '200 OK',
    piiRedacted: true,
    redactedTypes: ['PHONE'],
    promptSnippet: 'Hi, my phone is [PHONE_REDACTED]. Can you check refund for ORD-1001?',
    responseSnippet: 'Your refund for order ORD-1001 is currently being processed (initiated Dec 20).'
  },
  {
    id: 'tr_9080f',
    timestamp: '2026-12-22 21:42:05',
    team: 'Customer Support',
    model: 'gemini-2.0-flash',
    requestedModel: 'auto',
    provider: 'gemini',
    inputTokens: 280,
    outputTokens: 96,
    costInr: 0.03,
    latencyMs: 910,
    gatewayOverheadMs: 24,
    cache: 'MISS',
    fallback: true,
    fallbackReason: 'OpenAI returned 503 (Chaos Hook / Upstream Error) -> Retried -> Fell back to Gemini',
    status: '200 OK',
    piiRedacted: false,
    redactedTypes: [],
    promptSnippet: 'Where is my refund for order ORD-1002?',
    responseSnippet: 'Order ORD-1002 is eligible for refund. Would you like me to initiate a refund request?'
  },
  {
    id: 'tr_9079c',
    timestamp: '2026-12-22 21:39:48',
    team: 'Sales Automation',
    model: 'gemini-2.0-flash',
    requestedModel: 'auto',
    provider: 'gemini',
    inputTokens: 195,
    outputTokens: 0,
    costInr: 0.0,
    latencyMs: 34,
    gatewayOverheadMs: 34,
    cache: 'HIT',
    fallback: false,
    fallbackReason: null,
    status: '200 OK',
    piiRedacted: false,
    redactedTypes: [],
    promptSnippet: 'What are Tomato standard enterprise SLA response times?',
    responseSnippet: 'Tomato Enterprise SLA guarantees 99.9% uptime and 2-hour P1 incident response.'
  },
  {
    id: 'tr_9078b',
    timestamp: '2026-12-22 21:35:19',
    team: 'Marketing',
    model: 'gpt-4o',
    requestedModel: 'gpt-4o',
    provider: 'openai',
    inputTokens: 890,
    outputTokens: 410,
    costInr: 0.82,
    latencyMs: 1420,
    gatewayOverheadMs: 19,
    cache: 'MISS',
    fallback: false,
    fallbackReason: null,
    status: '200 OK',
    piiRedacted: true,
    redactedTypes: ['EMAIL'],
    promptSnippet: 'Draft a customer newsletter reply for [EMAIL_REDACTED] regarding festive offers.',
    responseSnippet: 'Hello! Thank you for reaching out about our seasonal festive offers...'
  },
  {
    id: 'tr_9077a',
    timestamp: '2026-12-22 21:30:02',
    team: 'HR Automation',
    model: 'auto',
    requestedModel: 'auto',
    provider: 'none',
    inputTokens: 0,
    outputTokens: 0,
    costInr: 0.0,
    latencyMs: 11,
    gatewayOverheadMs: 11,
    cache: 'MISS',
    fallback: false,
    fallbackReason: 'Monthly INR budget exceeded (₹4,120 / ₹4,000)',
    status: '429 LIMIT',
    piiRedacted: false,
    redactedTypes: [],
    promptSnippet: 'Summarize candidate resume for senior backend role.',
    responseSnippet: '{"error": {"code": "budget_exceeded", "message": "Team monthly INR budget limit reached."}}'
  },
  {
    id: 'tr_9076d',
    timestamp: '2026-12-22 21:24:51',
    team: 'Operations',
    model: 'gemini-2.0-flash',
    requestedModel: 'auto',
    provider: 'gemini',
    inputTokens: 320,
    outputTokens: 110,
    costInr: 0.04,
    latencyMs: 660,
    gatewayOverheadMs: 16,
    cache: 'MISS',
    fallback: false,
    fallbackReason: null,
    status: '200 OK',
    piiRedacted: false,
    redactedTypes: [],
    promptSnippet: 'Classify courier delay reason: Heavy rain in Bengaluru hub.',
    responseSnippet: '{"category": "weather_delay", "urgency": "medium", "requires_human": false}'
  }
];

const INITIAL_CACHE_ENTRIES = [
  {
    id: 'ce_1',
    query: 'What are Tomato standard enterprise SLA response times?',
    team: 'Sales Automation',
    similarity: 0.98,
    model: 'gemini-2.0-flash',
    createdAt: '2026-12-22 21:20:00',
    expiresAt: '2026-12-22 21:50:00',
    status: 'Active'
  },
  {
    id: 'ce_2',
    query: 'Explain Tomato 7-day return policy for damaged electronics.',
    team: 'Customer Support',
    similarity: 0.95,
    model: 'gpt-4o-mini',
    createdAt: '2026-12-22 21:28:12',
    expiresAt: '2026-12-22 21:58:12',
    status: 'Active'
  },
  {
    id: 'ce_3',
    query: 'How do I submit an expense reimbursement in India?',
    team: 'Finance',
    similarity: 0.94,
    model: 'gpt-4o',
    createdAt: '2026-12-22 21:31:45',
    expiresAt: '2026-12-22 22:01:45',
    status: 'Active'
  },
  {
    id: 'ce_4',
    query: 'Summarize Tomato API authentication header requirements.',
    team: 'Engineering',
    similarity: 0.96,
    model: 'gpt-4o-mini',
    createdAt: '2026-12-22 21:35:00',
    expiresAt: '2026-12-22 22:05:00',
    status: 'Active'
  }
];

const MOCK_ORDERS_DB = {
  'ORD-1001': {
    order_id: 'ORD-1001',
    customer_name: 'Rahul Verma',
    item: 'Noise-Cancelling Wireless Headphones',
    amount_inr: 4999,
    order_date: '2026-12-14',
    order_status: 'Delivered',
    refund_status: 'Processing',
    eligible_for_new_refund: false,
    eta_days: '3–5 business days'
  },
  'ORD-1002': {
    order_id: 'ORD-1002',
    customer_name: 'Sneha Kulkarni',
    item: 'Ergonomic Mechanical Keyboard',
    amount_inr: 6499,
    order_date: '2026-12-18',
    order_status: 'Delivered',
    refund_status: 'Not Initiated',
    eligible_for_new_refund: true,
    eta_days: '5 business days upon approval'
  },
  'ORD-1003': {
    order_id: 'ORD-1003',
    customer_name: 'Arjun Nair',
    item: 'USB-C 100W Power Adapter',
    amount_inr: 2199,
    order_date: '2026-11-02',
    order_status: 'Delivered',
    refund_status: 'Ineligible (Past 30-day window)',
    eligible_for_new_refund: false,
    eta_days: 'N/A'
  }
};

const REQUEST_VOLUME_DATA = [
  { day: '16 Dec', total: 310000, success: 308500, failed: 1500 },
  { day: '17 Dec', total: 335000, success: 333700, failed: 1300 },
  { day: '18 Dec', total: 362000, success: 360100, failed: 1900 },
  { day: '19 Dec', total: 348000, success: 346800, failed: 1200 },
  { day: '20 Dec', total: 380000, success: 378600, failed: 1400 },
  { day: '21 Dec', total: 369000, success: 367500, failed: 1500 },
  { day: '22 Dec', total: 376000, success: 374400, failed: 1600 }
];

const SPEND_DATA = [
  { day: '16 Dec', openai: 4100, gemini: 2200, total: 6300 },
  { day: '17 Dec', openai: 4350, gemini: 2400, total: 6750 },
  { day: '18 Dec', openai: 4600, gemini: 2550, total: 7150 },
  { day: '19 Dec', openai: 4200, gemini: 2480, total: 6680 },
  { day: '20 Dec', openai: 4850, gemini: 2700, total: 7550 },
  { day: '21 Dec', openai: 4520, gemini: 2610, total: 7130 },
  { day: '22 Dec', openai: 4310, gemini: 2420, total: 6730 }
];

const AUDIT_LOGS_DATA = [
  { id: 'aud_1', time: '2026-12-22 21:15', actor: 'Aarav Kulkarni (Platform Admin)', action: 'Promoted prompt refund_resolution to v3', target: 'Prompt Registry', ip: '10.24.8.14' },
  { id: 'aud_2', time: '2026-12-22 19:40', actor: 'System Circuit Breaker', action: 'Recovered OpenAI provider (HALF-OPEN -> CLOSED)', target: 'Providers', ip: 'internal-gw-02' },
  { id: 'aud_3', time: '2026-12-22 18:05', actor: 'Priya Nair (Team Admin)', action: 'Generated API key Refund Agent Production', target: 'Customer Support', ip: '10.24.12.91' },
  { id: 'aud_4', time: '2026-12-22 16:22', actor: 'Budget Enforcer', action: 'Suspended HR Automation team (₹4,120 / ₹4,000)', target: 'Budgets', ip: 'internal-gw-01' },
  { id: 'aud_5', time: '2026-12-22 14:10', actor: 'Aarav Kulkarni (Platform Admin)', action: 'Updated Semantic Cache threshold to 0.92', target: 'Semantic Cache', ip: '10.24.8.14' }
];

// ============================================================================
// UTILITY COMPONENTS (Strict White Theme, Crisp Borders, Compact Typography)
// ============================================================================

const TomatoLogo = () => (
  <svg width="28" height="28" viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg" aria-label="Tomato AI Logo">
    <rect width="32" height="32" rx="8" fill="#D93636" />
    <circle cx="16" cy="17.5" r="7.5" fill="#FFFFFF" />
    <path d="M16 7.5C16 7.5 17.8 9.2 19.8 9.2C18.5 10.6 17.2 11 16 11C14.8 11 13.5 10.6 12.2 9.2C14.2 9.2 16 7.5 16 7.5Z" fill="#FFFFFF" />
    <circle cx="16" cy="17.5" r="3" fill="#D93636" />
  </svg>
);

const Badge = ({ children, variant = 'neutral' }) => {
  const styles = {
    neutral: 'bg-[#F3F4F6] text-[#525252] border-[#E5E7EB]',
    brand: 'bg-[#FFF1F1] text-[#D93636] border-[#FAD4D4]',
    success: 'bg-[#ECFDF5] text-[#16803C] border-[#BBF7D0]',
    warning: 'bg-[#FFFBEB] text-[#D97706] border-[#FDE68A]',
    error: 'bg-[#FEF2F2] text-[#DC2626] border-[#FECACA]',
    info: 'bg-[#EFF6FF] text-[#2563EB] border-[#BFDBFE]'
  };
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-medium border ${styles[variant] || styles.neutral}`}>
      {children}
    </span>
  );
};

const Card = ({ children, className = '' }) => (
  <div className={`bg-white border border-[#E8E8E8] rounded-lg shadow-[0_1px_2px_rgba(0,0,0,0.02)] ${className}`}>
    {children}
  </div>
);

const SectionHeader = ({ title, subtitle, actions }) => (
  <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 mb-5">
    <div>
      <h1 className="text-xl font-semibold text-[#252525] tracking-tight">{title}</h1>
      {subtitle && <p className="text-[13px] text-[#737373] mt-0.5">{subtitle}</p>}
    </div>
    {actions && <div className="flex items-center gap-2 flex-wrap">{actions}</div>}
  </div>
);

const KpiCard = ({ label, value, trend, trendPositive, subtext, onClick }) => (
  <Card
    className={`p-4 ${onClick ? 'cursor-pointer hover:border-[#D4D4D4] transition-colors' : ''}`}
  >
    <div onClick={onClick}>
      <div className="text-[12px] font-medium text-[#737373]">{label}</div>
      <div className="mt-1.5 flex items-baseline justify-between gap-2">
        <div className="text-2xl font-semibold text-[#252525] tracking-tight">{value}</div>
        {trend && (
          <span
            className={`text-[11px] font-medium px-1.5 py-0.5 rounded ${
              trendPositive
                ? 'bg-[#ECFDF5] text-[#16803C]'
                : 'bg-[#FEF2F2] text-[#DC2626]'
            }`}
          >
            {trend}
          </span>
        )}
      </div>
      {subtext && <div className="text-[11px] text-[#737373] mt-1">{subtext}</div>}
    </div>
  </Card>
);

const Button = ({ children, variant = 'primary', size = 'md', onClick, disabled, className = '', type = 'button' }) => {
  const base = 'inline-flex items-center justify-center gap-1.5 font-medium rounded-md transition-colors focus:outline-none disabled:opacity-50 disabled:cursor-not-allowed';
  const variants = {
    primary: 'bg-[#D93636] text-white hover:bg-[#B92C2C] border border-[#D93636]',
    secondary: 'bg-white text-[#252525] hover:bg-[#F7F7F7] border border-[#E0E0E0]',
    ghost: 'bg-transparent text-[#525252] hover:bg-[#F3F4F6] border border-transparent',
    danger: 'bg-white text-[#DC2626] hover:bg-[#FEF2F2] border border-[#FECACA]'
  };
  const sizes = {
    sm: 'text-[12px] px-2.5 py-1.5',
    md: 'text-[13px] px-3.5 py-2'
  };
  return (
    <button
      type={type}
      disabled={disabled}
      onClick={onClick}
      className={`${base} ${variants[variant]} ${sizes[size]} ${className}`}
    >
      {children}
    </button>
  );
};

// ============================================================================
// NAVIGATION CONFIGURATION
// ============================================================================

const NAV_GROUPS = [
  {
    label: 'OVERVIEW',
    items: [{ id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard }]
  },
  {
    label: 'GATEWAY',
    items: [
      { id: 'playground', label: 'API Playground', icon: Terminal },
      { id: 'providers', label: 'Providers & Routing', icon: Server },
      { id: 'cache', label: 'Semantic Cache', icon: Database }
    ]
  },
  {
    label: 'MANAGEMENT',
    items: [
      { id: 'teams', label: 'Teams', icon: Users },
      { id: 'keys', label: 'API Keys', icon: Key },
      { id: 'budgets', label: 'Budgets & Usage', icon: Wallet }
    ]
  },
  {
    label: 'AI OPERATIONS',
    items: [
      { id: 'prompts', label: 'Prompt Registry', icon: FileText },
      { id: 'evals', label: 'Evaluations', icon: FlaskConical },
      { id: 'agent', label: 'AI Agents', icon: Bot }
    ]
  },
  {
    label: 'OBSERVABILITY',
    items: [
      { id: 'traces', label: 'Request Traces', icon: Activity },
      { id: 'health', label: 'System Health', icon: HeartPulse }
    ]
  },
  {
    label: 'SECURITY',
    items: [
      { id: 'guardrails', label: 'Guardrails', icon: Shield },
      { id: 'audit', label: 'Audit Logs', icon: ClipboardList }
    ]
  },
  {
    label: 'BLUEPRINT & LABS',
    items: [
      { id: 'architecture', label: 'Architecture', icon: Layers },
      { id: 'api-docs', label: 'API Contracts', icon: Code2 },
      { id: 'bonus', label: 'Bonus Labs', icon: Sparkles },
      { id: 'settings', label: 'Settings', icon: Settings }
    ]
  }
];

const PAGE_META = {
  dashboard: { title: 'Overview', group: 'Overview' },
  playground: { title: 'Gateway Playground', group: 'Gateway' },
  providers: { title: 'Providers & Routing', group: 'Gateway' },
  cache: { title: 'Semantic Cache', group: 'Gateway' },
  teams: { title: 'Teams', group: 'Management' },
  keys: { title: 'API Keys', group: 'Management' },
  budgets: { title: 'Budgets & Usage', group: 'Management' },
  prompts: { title: 'Prompt Registry', group: 'AI Operations' },
  evals: { title: 'Evaluation Centre', group: 'AI Operations' },
  agent: { title: 'Refund Resolution Agent', group: 'AI Operations' },
  traces: { title: 'Request Traces', group: 'Observability' },
  health: { title: 'System Health', group: 'Observability' },
  guardrails: { title: 'Guardrails & Security', group: 'Security' },
  audit: { title: 'Audit Logs', group: 'Security' },
  architecture: { title: 'System Architecture', group: 'Blueprint' },
  'api-docs': { title: 'API Contracts & Eval Hooks', group: 'Blueprint' },
  bonus: { title: 'Bonus Capabilities', group: 'Labs' },
  settings: { title: 'Settings', group: 'System' }
};

// ============================================================================
// MAIN APPLICATION
// ============================================================================

export default function App() {
  const [activePage, setActivePage] = useState('dashboard');
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [dateRange, setDateRange] = useState('Last 7 days');
  const [globalSearch, setGlobalSearch] = useState('');
  const [toast, setToast] = useState(null);
  const [confirmDialog, setConfirmDialog] = useState(null);

  // Core Shared Platform State (Mock Blueprint Data)
  const [teams, setTeams] = useState(INITIAL_TEAMS);
  const [selectedTeamId, setSelectedTeamId] = useState(null);
  const [apiKeys, setApiKeys] = useState(INITIAL_API_KEYS);
  const [prompts, setPrompts] = useState(INITIAL_PROMPTS);
  const [traces, setTraces] = useState(INITIAL_TRACES);
  const [selectedTraceId, setSelectedTraceId] = useState(null);
  const [cacheEntries, setCacheEntries] = useState(INITIAL_CACHE_ENTRIES);
  const [cacheConfig, setCacheConfig] = useState({
    enabled: true,
    similarityThreshold: 0.92,
    ttlMinutes: 30,
    maxEntries: 50000,
    teamIsolation: true,
    bypassToolCalls: true
  });
  const [guardrails, setGuardrails] = useState({
    phone: true,
    email: true,
    aadhaar: true,
    pan: true,
    jsonValidation: true,
    maxRepairRetries: 1
  });
  const [circuitBreakers, setCircuitBreakers] = useState({
    openai: { state: 'CLOSED', failures: 0, threshold: 5, timeoutSec: 30 },
    gemini: { state: 'CLOSED', failures: 0, threshold: 5, timeoutSec: 30 }
  });

  const notify = (message, type = 'success') => {
    setToast({ message, type, id: Date.now() });
  };

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 3500);
    return () => clearTimeout(t);
  }, [toast]);

  const navigate = (page) => {
    setActivePage(page);
    setSidebarOpen(false);
    if (page !== 'teams') setSelectedTeamId(null);
  };

  const inspectTrace = (traceId) => {
    setSelectedTraceId(traceId);
    setActivePage('traces');
  };

  const addSimulatedTrace = (newTrace) => {
    setTraces((prev) => [newTrace, ...prev]);
  };

  const meta = PAGE_META[activePage] || { title: 'Overview', group: 'Overview' };

  return (
    <div className="min-h-screen bg-[#F7F7F7] text-[#252525] flex font-sans antialiased">
      {/* Mobile Sidebar Backdrop */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 bg-black/25 z-30 lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* LEFT SIDEBAR (Fixed 240px, Pure White) */}
      <aside
        className={`fixed lg:sticky top-0 left-0 z-40 h-screen w-[240px] bg-white border-r border-[#E8E8E8] flex flex-col shrink-0 transition-transform duration-150 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'
        }`}
      >
        {/* Brand Header */}
        <div className="h-14 px-4 flex items-center justify-between border-b border-[#E8E8E8]">
          <div className="flex items-center gap-2.5 cursor-pointer" onClick={() => navigate('dashboard')}>
            <TomatoLogo />
            <div>
              <div className="text-[14px] font-bold tracking-tight text-[#252525] leading-none">
                TOMATO AI
              </div>
              <div className="text-[10px] text-[#737373] mt-0.5 leading-none">
                LLM Gateway Platform
              </div>
            </div>
          </div>
          <button
            className="lg:hidden p-1 text-[#737373] hover:text-[#252525]"
            onClick={() => setSidebarOpen(false)}
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Workspace Selector */}
        <div className="px-3 py-2.5 border-b border-[#E8E8E8]">
          <div className="flex items-center justify-between px-2.5 py-1.5 rounded-md bg-[#F7F7F7] border border-[#E8E8E8]">
            <div className="flex items-center gap-2 min-w-0">
              <div className="w-5 h-5 rounded bg-[#D93636] text-white text-[10px] font-bold flex items-center justify-center shrink-0">
                TC
              </div>
              <span className="text-[12px] font-medium text-[#252525] truncate">
                Tomato Corporation
              </span>
            </div>
            <Badge variant="neutral">40 Teams</Badge>
          </div>
        </div>

        {/* Navigation Links */}
        <nav className="flex-1 overflow-y-auto px-3 py-3 space-y-4">
          {NAV_GROUPS.map((group) => (
            <div key={group.label}>
              <div className="px-2.5 mb-1 text-[10px] font-semibold tracking-wider text-[#737373] uppercase">
                {group.label}
              </div>
              <div className="space-y-0.5">
                {group.items.map((item) => {
                  const Icon = item.icon;
                  const isActive = activePage === item.id;
                  return (
                    <button
                      key={item.id}
                      onClick={() => navigate(item.id)}
                      className={`w-full flex items-center gap-2.5 px-2.5 py-1.5 rounded-md text-[13px] font-medium transition-colors ${
                        isActive
                          ? 'bg-[#FFF1F1] text-[#D93636]'
                          : 'text-[#525252] hover:bg-[#F7F7F7] hover:text-[#252525]'
                      }`}
                    >
                      <Icon className={`w-4 h-4 shrink-0 ${isActive ? 'text-[#D93636]' : 'text-[#737373]'}`} />
                      <span className="truncate">{item.label}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>

        {/* Bottom User Profile */}
        <div className="p-3 border-t border-[#E8E8E8] bg-white space-y-2">
          <button
            onClick={() => navigate('api-docs')}
            className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-md text-[12px] text-[#737373] hover:bg-[#F7F7F7] hover:text-[#252525]"
          >
            <HelpCircle className="w-3.5 h-3.5" />
            <span>Help & API Contracts</span>
          </button>
          <div className="flex items-center justify-between px-2 py-1.5 rounded-md border border-[#E8E8E8] bg-[#FAFAFA]">
            <div className="flex items-center gap-2 min-w-0">
              <div className="w-7 h-7 rounded-full bg-[#FFF1F1] border border-[#FAD4D4] text-[#D93636] text-[11px] font-semibold flex items-center justify-center shrink-0">
                AK
              </div>
              <div className="min-w-0">
                <div className="text-[12px] font-medium text-[#252525] truncate">Aarav Kulkarni</div>
                <div className="text-[10px] text-[#737373] truncate">Platform Admin</div>
              </div>
            </div>
            <button
              title="Sign out (Demo)"
              onClick={() => notify('Demo session active — default Platform Admin account.', 'info')}
              className="p-1 text-[#737373] hover:text-[#D93636]"
            >
              <LogOut className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </aside>

      {/* MAIN SHELL (Top Header + Content) */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* TOP HEADER */}
        <header className="sticky top-0 z-20 h-14 bg-white border-b border-[#E8E8E8] px-4 lg:px-6 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">
            <button
              className="lg:hidden p-1.5 rounded-md border border-[#E8E8E8] text-[#525252]"
              onClick={() => setSidebarOpen(true)}
            >
              <Menu className="w-4 h-4" />
            </button>
            <div className="flex items-center gap-1.5 text-[13px] truncate">
              <span className="text-[#737373] hidden sm:inline">{meta.group}</span>
              <ChevronRight className="w-3.5 h-3.5 text-[#A3A3A3] hidden sm:inline" />
              <span className="font-semibold text-[#252525] truncate">{meta.title}</span>
            </div>
            <Badge variant="brand">Interactive Blueprint · Mock Data</Badge>
          </div>

          <div className="flex items-center gap-2.5">
            {/* Global Search */}
            <div className="relative hidden md:block">
              <Search className="w-3.5 h-3.5 text-[#737373] absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={globalSearch}
                onChange={(e) => setGlobalSearch(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && globalSearch.trim()) {
                    const q = globalSearch.toLowerCase();
                    if (q.includes('trace')) navigate('traces');
                    else if (q.includes('team')) navigate('teams');
                    else if (q.includes('prompt')) navigate('prompts');
                    else if (q.includes('cache')) navigate('cache');
                    else if (q.includes('agent') || q.includes('refund')) navigate('agent');
                    else notify(`Filtered view for "${globalSearch}"`, 'info');
                  }
                }}
                placeholder="Jump to traces, teams, prompts..."
                className="w-56 pl-8 pr-3 py-1.5 text-[12px] bg-[#F7F7F7] border border-[#E8E8E8] rounded-md focus:bg-white focus:border-[#D93636] focus:outline-none"
              />
            </div>

            {/* Date Range */}
            <select
              value={dateRange}
              onChange={(e) => setDateRange(e.target.value)}
              className="hidden sm:block text-[12px] bg-white border border-[#E8E8E8] rounded-md px-2.5 py-1.5 text-[#252525] focus:outline-none focus:border-[#D93636]"
            >
              <option>Last 24 hours</option>
              <option>Last 7 days</option>
              <option>Last 30 days</option>
            </select>

            <button
              onClick={() => navigate('api-docs')}
              className="hidden sm:inline-flex items-center gap-1 text-[12px] font-medium text-[#525252] hover:text-[#D93636] px-2 py-1.5"
            >
              <Code2 className="w-3.5 h-3.5" />
              <span>API Docs</span>
            </button>

            <button
              onClick={() => notify('No critical alerts. Operations team at 84% monthly budget.', 'info')}
              className="relative p-1.5 rounded-md border border-[#E8E8E8] text-[#525252] hover:bg-[#F7F7F7]"
              title="Notifications"
            >
              <Bell className="w-4 h-4" />
              <span className="absolute top-1 right-1 w-1.5 h-1.5 rounded-full bg-[#D93636]" />
            </button>
          </div>
        </header>

        {/* MAIN CONTENT AREA */}
        <main className="flex-1 p-4 lg:p-6 max-w-[1440px] w-full mx-auto">
          {activePage === 'dashboard' && (
            <DashboardScreen
              teams={teams}
              traces={traces}
              navigate={navigate}
              onSelectTeam={(id) => {
                setSelectedTeamId(id);
                setActivePage('teams');
              }}
            />
          )}
          {activePage === 'playground' && (
            <PlaygroundScreen
              teams={teams}
              apiKeys={apiKeys}
              onTraceCreated={addSimulatedTrace}
              onInspectTrace={inspectTrace}
              notify={notify}
            />
          )}
          {activePage === 'providers' && (
            <ProvidersScreen
              circuitBreakers={circuitBreakers}
              setCircuitBreakers={setCircuitBreakers}
              notify={notify}
            />
          )}
          {activePage === 'cache' && (
            <CacheScreen
              entries={cacheEntries}
              setEntries={setCacheEntries}
              config={cacheConfig}
              setConfig={setCacheConfig}
              notify={notify}
              setConfirmDialog={setConfirmDialog}
            />
          )}
          {activePage === 'teams' && (
            <TeamsScreen
              teams={teams}
              setTeams={setTeams}
              apiKeys={apiKeys}
              selectedTeamId={selectedTeamId}
              setSelectedTeamId={setSelectedTeamId}
              notify={notify}
            />
          )}
          {activePage === 'keys' && (
            <ApiKeysScreen
              apiKeys={apiKeys}
              setApiKeys={setApiKeys}
              teams={teams}
              notify={notify}
              setConfirmDialog={setConfirmDialog}
            />
          )}
          {activePage === 'budgets' && (
            <BudgetsScreen
              teams={teams}
              setTeams={setTeams}
              traces={traces}
              notify={notify}
            />
          )}
          {activePage === 'prompts' && (
            <PromptRegistryScreen
              prompts={prompts}
              setPrompts={setPrompts}
              notify={notify}
              setConfirmDialog={setConfirmDialog}
            />
          )}
          {activePage === 'evals' && (
            <EvaluationScreen
              prompts={prompts}
              setPrompts={setPrompts}
              notify={notify}
              setConfirmDialog={setConfirmDialog}
            />
          )}
          {activePage === 'agent' && (
            <RefundAgentScreen
              prompts={prompts}
              onTraceCreated={addSimulatedTrace}
              onInspectTrace={inspectTrace}
              notify={notify}
            />
          )}
          {activePage === 'traces' && (
            <TracesScreen
              traces={traces}
              selectedTraceId={selectedTraceId}
              setSelectedTraceId={setSelectedTraceId}
            />
          )}
          {activePage === 'health' && <SystemHealthScreen />}
          {activePage === 'guardrails' && (
            <GuardrailsScreen
              guardrails={guardrails}
              setGuardrails={setGuardrails}
              teams={teams}
              setTeams={setTeams}
              notify={notify}
            />
          )}
          {activePage === 'audit' && <AuditLogsScreen />}
          {activePage === 'architecture' && <ArchitectureScreen navigate={navigate} />}
          {activePage === 'api-docs' && <ApiContractsScreen notify={notify} />}
          {activePage === 'bonus' && <BonusLabsScreen notify={notify} />}
          {activePage === 'settings' && <SettingsScreen notify={notify} />}
        </main>
      </div>

      {/* TOAST NOTIFICATION */}
      {toast && (
        <div className="fixed bottom-5 right-5 z-50 bg-white border border-[#E8E8E8] shadow-md rounded-lg px-4 py-3 flex items-center gap-2.5 max-w-md">
          {toast.type === 'success' && <CheckCircle2 className="w-4 h-4 text-[#16803C] shrink-0" />}
          {toast.type === 'error' && <XCircle className="w-4 h-4 text-[#DC2626] shrink-0" />}
          {toast.type === 'info' && <Info className="w-4 h-4 text-[#2563EB] shrink-0" />}
          <span className="text-[13px] text-[#252525]">{toast.message}</span>
          <button onClick={() => setToast(null)} className="text-[#737373] hover:text-[#252525] ml-2">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* CONFIRMATION MODAL (No window.confirm) */}
      {confirmDialog && (
        <div className="fixed inset-0 z-50 bg-black/30 flex items-center justify-center p-4">
          <Card className="w-full max-w-md p-5">
            <div className="flex items-start gap-3">
              <div className="p-2 rounded-full bg-[#FFF1F1] text-[#D93636]">
                <AlertTriangle className="w-4 h-4" />
              </div>
              <div className="flex-1">
                <h3 className="text-[15px] font-semibold text-[#252525]">{confirmDialog.title}</h3>
                <p className="text-[13px] text-[#737373] mt-1">{confirmDialog.message}</p>
              </div>
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <Button variant="secondary" size="sm" onClick={() => setConfirmDialog(null)}>
                Cancel
              </Button>
              <Button
                variant="primary"
                size="sm"
                onClick={() => {
                  confirmDialog.onConfirm();
                  setConfirmDialog(null);
                }}
              >
                {confirmDialog.confirmLabel || 'Confirm'}
              </Button>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// SCREEN 01 — OVERVIEW DASHBOARD
// ============================================================================

function DashboardScreen({ teams, navigate, onSelectTeam }) {
  return (
    <div className="space-y-5">
      <SectionHeader
        title="Overview"
        subtitle="Monitor your AI infrastructure, spending, model performance and operational health."
        actions={
          <>
            <Button variant="secondary" size="sm" onClick={() => navigate('traces')}>
              <Activity className="w-3.5 h-3.5" /> View Traces
            </Button>
            <Button variant="secondary" size="sm" onClick={() => navigate('playground')}>
              <Terminal className="w-3.5 h-3.5" /> Test Gateway
            </Button>
            <Button variant="primary" size="sm" onClick={() => navigate('teams')}>
              <Plus className="w-3.5 h-3.5" /> Create Team
            </Button>
          </>
        }
      />

      {/* 5 KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3.5">
        <KpiCard label="Total Requests" value="2.48M" trend="+12.8%" trendPositive subtext="vs previous period" onClick={() => navigate('traces')} />
        <KpiCard label="Total AI Spend" value="₹48,290" trend="+8.2%" trendPositive={false} subtext="INR across 40 teams" onClick={() => navigate('budgets')} />
        <KpiCard label="Average Latency" value="842 ms" trend="-6.4%" trendPositive subtext="p95: 1,410 ms · GW: 19 ms" onClick={() => navigate('traces')} />
        <KpiCard label="Cache Hit Rate" value="34.8%" trend="+4.1%" trendPositive subtext="Semantic threshold 0.92" onClick={() => navigate('cache')} />
        <KpiCard label="Error Rate" value="0.42%" trend="-0.15%" trendPositive subtext="Auto-fallback active" onClick={() => navigate('providers')} />
      </div>

      {/* Charts Row */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card className="p-4">
          <div className="flex items-center justify-between mb-3">
            <div>
              <h2 className="text-[14px] font-semibold text-[#252525]">Request Volume</h2>
              <p className="text-[12px] text-[#737373]">Daily total, successful, and failed gateway requests</p>
            </div>
            <Badge variant="neutral">Demo Data</Badge>
          </div>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={REQUEST_VOLUME_DATA} margin={{ top: 5, right: 10, left: -15, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#F0F0F0" />
                <XAxis dataKey="day" tick={{ fontSize: 11, fill: '#737373' }} />
                <YAxis tick={{ fontSize: 11, fill: '#737373' }} tickFormatter={(v) => `${v / 1000}k`} />
                <Tooltip contentStyle={{ fontSize: 12, borderRadius: 6, border: '1px solid #E8E8E8' }} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Line type="monotone" dataKey="total" name="Total" stroke="#252525" strokeWidth={2} dot={false} />
                <Line type="monotone" dataKey="success" name="Successful" stroke="#16803C" strokeWidth={2} dot={false} />
                <Line type="monotone" dataKey="failed" name="Failed" stroke="#D93636" strokeWidth={1.5} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-4">
          <div className="flex items-center justify-between mb-3">
            <div>
              <h2 className="text-[14px] font-semibold text-[#252525]">AI Spending (INR)</h2>
              <p className="text-[12px] text-[#737373]">Daily provider-wise spend across OpenAI and Google Gemini</p>
            </div>
            <Badge variant="neutral">₹48,290 Total</Badge>
          </div>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={SPEND_DATA} margin={{ top: 5, right: 10, left: -15, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#F0F0F0" />
                <XAxis dataKey="day" tick={{ fontSize: 11, fill: '#737373' }} />
                <YAxis tick={{ fontSize: 11, fill: '#737373' }} tickFormatter={(v) => `₹${v}`} />
                <Tooltip contentStyle={{ fontSize: 12, borderRadius: 6, border: '1px solid #E8E8E8' }} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="openai" name="OpenAI (₹)" stackId="a" fill="#D93636" radius={[0, 0, 0, 0]} />
                <Bar dataKey="gemini" name="Google Gemini (₹)" stackId="a" fill="#525252" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      {/* Provider Health + Quick Actions */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card className="p-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Server className="w-4 h-4 text-[#252525]" />
              <span className="text-[14px] font-semibold">OpenAI</span>
            </div>
            <Badge variant="success">Operational</Badge>
          </div>
          <div className="grid grid-cols-2 gap-3 mt-4 text-[12px]">
            <div>
              <div className="text-[#737373]">Availability</div>
              <div className="font-semibold text-[#252525] mt-0.5">99.92%</div>
            </div>
            <div>
              <div className="text-[#737373]">Avg Latency</div>
              <div className="font-semibold text-[#252525] mt-0.5">780 ms</div>
            </div>
          </div>
          <div className="mt-3 pt-3 border-t border-[#F0F0F0] flex items-center justify-between text-[11px] text-[#737373]">
            <span>Circuit Breaker: CLOSED</span>
            <button onClick={() => navigate('providers')} className="text-[#D93636] font-medium hover:underline">
              Configure →
            </button>
          </div>
        </Card>

        <Card className="p-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Server className="w-4 h-4 text-[#252525]" />
              <span className="text-[14px] font-semibold">Google Gemini</span>
            </div>
            <Badge variant="success">Operational</Badge>
          </div>
          <div className="grid grid-cols-2 gap-3 mt-4 text-[12px]">
            <div>
              <div className="text-[#737373]">Availability</div>
              <div className="font-semibold text-[#252525] mt-0.5">99.98%</div>
            </div>
            <div>
              <div className="text-[#737373]">Avg Latency</div>
              <div className="font-semibold text-[#252525] mt-0.5">690 ms</div>
            </div>
          </div>
          <div className="mt-3 pt-3 border-t border-[#F0F0F0] flex items-center justify-between text-[11px] text-[#737373]">
            <span>Circuit Breaker: CLOSED</span>
            <button onClick={() => navigate('providers')} className="text-[#D93636] font-medium hover:underline">
              Configure →
            </button>
          </div>
        </Card>

        <Card className="p-4">
          <h3 className="text-[14px] font-semibold text-[#252525] mb-3">Quick Actions</h3>
          <div className="grid grid-cols-2 gap-2">
            <Button variant="secondary" size="sm" onClick={() => navigate('teams')} className="justify-start">
              <Users className="w-3.5 h-3.5 text-[#D93636]" /> Create Team
            </Button>
            <Button variant="secondary" size="sm" onClick={() => navigate('keys')} className="justify-start">
              <Key className="w-3.5 h-3.5 text-[#D93636]" /> Generate Key
            </Button>
            <Button variant="secondary" size="sm" onClick={() => navigate('playground')} className="justify-start">
              <Terminal className="w-3.5 h-3.5 text-[#D93636]" /> Test Gateway
            </Button>
            <Button variant="secondary" size="sm" onClick={() => navigate('prompts')} className="justify-start">
              <FileText className="w-3.5 h-3.5 text-[#D93636]" /> Create Prompt
            </Button>
            <Button variant="secondary" size="sm" onClick={() => navigate('agent')} className="justify-start col-span-2">
              <Bot className="w-3.5 h-3.5 text-[#D93636]" /> Launch Refund Resolution Agent
            </Button>
          </div>
        </Card>
      </div>

      {/* Top Teams Table + Recent Activity */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card className="lg:col-span-2 overflow-hidden">
          <div className="px-4 py-3 border-b border-[#E8E8E8] flex items-center justify-between">
            <h2 className="text-[14px] font-semibold text-[#252525]">Top Teams by Spending</h2>
            <button onClick={() => navigate('budgets')} className="text-[12px] text-[#D93636] font-medium hover:underline">
              View all budgets
            </button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-[#E8E8E8] bg-[#FAFAFA] text-[11px] font-semibold text-[#737373] uppercase">
                  <th className="py-2.5 px-4">Team</th>
                  <th className="py-2.5 px-4">Requests</th>
                  <th className="py-2.5 px-4">Tokens</th>
                  <th className="py-2.5 px-4">Spend</th>
                  <th className="py-2.5 px-4">Budget Used</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F0F0F0] text-[13px]">
                {teams.slice(0, 5).map((t) => {
                  const pct = Math.round((t.currentSpendInr / t.monthlyBudgetInr) * 100);
                  return (
                    <tr
                      key={t.id}
                      onClick={() => onSelectTeam(t.id)}
                      className="hover:bg-[#FAFAFA] cursor-pointer"
                    >
                      <td className="py-2.5 px-4 font-medium text-[#252525]">{t.name}</td>
                      <td className="py-2.5 px-4 text-[#525252]">{(t.requests / 1000).toFixed(0)}K</td>
                      <td className="py-2.5 px-4 text-[#525252]">{(t.tokens / 1000000).toFixed(1)}M</td>
                      <td className="py-2.5 px-4 font-medium">₹{t.currentSpendInr.toLocaleString('en-IN')}</td>
                      <td className="py-2.5 px-4">
                        <div className="flex items-center gap-2">
                          <div className="w-20 h-1.5 bg-[#EFEFEF] rounded-full overflow-hidden">
                            <div
                              className={`h-full rounded-full ${
                                pct >= 80 ? 'bg-[#D93636]' : pct >= 60 ? 'bg-[#D97706]' : 'bg-[#16803C]'
                              }`}
                              style={{ width: `${Math.min(pct, 100)}%` }}
                            />
                          </div>
                          <span className="text-[12px] text-[#525252]">{pct}%</span>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>

        <Card className="p-4">
          <h2 className="text-[14px] font-semibold text-[#252525] mb-3">Recent Platform Activity</h2>
          <div className="space-y-3 text-[12px]">
            {[
              { title: 'New API key generated', desc: 'Customer Support · Refund Agent Production', time: '12m ago', variant: 'info' },
              { title: 'Provider fallback triggered', desc: 'OpenAI 503 → Gemini 2.0 Flash succeeded', time: '28m ago', variant: 'warning' },
              { title: 'Prompt version promoted', desc: 'refund_resolution v3 set to Production', time: '1h ago', variant: 'success' },
              { title: 'Budget warning triggered', desc: 'Operations reached 84% of ₹5,000 limit', time: '2h ago', variant: 'error' },
              { title: 'Circuit breaker recovered', desc: 'OpenAI state transitioned HALF-OPEN → CLOSED', time: '3h ago', variant: 'success' }
            ].map((ev, i) => (
              <div key={i} className="flex items-start justify-between gap-2 pb-2.5 border-b border-[#F2F2F2] last:border-0 last:pb-0">
                <div>
                  <div className="font-medium text-[#252525]">{ev.title}</div>
                  <div className="text-[#737373] mt-0.5">{ev.desc}</div>
                </div>
                <span className="text-[11px] text-[#737373] shrink-0">{ev.time}</span>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}

// ============================================================================
// SCREEN 02 — API PLAYGROUND (3-Column Developer Interface + Chaos Hook)
// ============================================================================

function PlaygroundScreen({ teams, apiKeys, onTraceCreated, onInspectTrace, notify }) {
  const [selectedTeamId, setSelectedTeamId] = useState(teams[0]?.id || '');
  const [selectedKeyId, setSelectedKeyId] = useState(apiKeys[0]?.id || '');
  const [model, setModel] = useState('auto');
  const [temperature, setTemperature] = useState(0.2);
  const [maxTokens, setMaxTokens] = useState(512);
  const [stream, setStream] = useState(true);
  const [toolsEnabled, setToolsEnabled] = useState(false);
  const [chaosHeader, setChaosHeader] = useState('none');
  const [messages, setMessages] = useState([
    { role: 'system', content: 'You are Tomato AI support assistant. Be concise and accurate.' },
    { role: 'user', content: 'Where is my refund for order ORD-1001? My phone is 9876543210.' }
  ]);
  const [inspectorTab, setInspectorTab] = useState('response');
  const [isStreaming, setIsStreaming] = useState(false);
  const [responseState, setResponseState] = useState(null);

  const selectedTeam = teams.find((t) => t.id === selectedTeamId) || teams[0];

  const requestPayload = useMemo(() => {
    const payload = {
      model,
      messages,
      temperature: Number(temperature),
      max_tokens: Number(maxTokens),
      stream
    };
    if (toolsEnabled) {
      payload.tools = [
        {
          type: 'function',
          function: {
            name: 'get_order_details',
            description: 'Fetch order and refund status from mock orders DB',
            parameters: {
              type: 'object',
              properties: { order_id: { type: 'string' } },
              required: ['order_id']
            }
          }
        }
      ];
    }
    return payload;
  }, [model, messages, temperature, maxTokens, stream, toolsEnabled]);

  const runSimulation = () => {
    setIsStreaming(true);
    const lastUserMsg = [...messages].reverse().find((m) => m.role === 'user')?.content || '';
    const hasPhone = /\b\d{10}\b/.test(lastUserMsg);
    const redactedPrompt = lastUserMsg.replace(/\b\d{10}\b/g, '[PHONE_REDACTED]');

    // Determine primary & fallback based on model + chaos header
    let primary = model === 'gemini-2.0-flash' ? 'gemini' : 'openai';
    let finalProvider = primary;
    let finalModel = primary === 'openai' ? 'gpt-4o-mini' : 'gemini-2.0-flash';
    let fallbackTriggered = false;
    let chaosLog = null;

    if (chaosHeader === `fail-provider=${primary}`) {
      fallbackTriggered = true;
      finalProvider = primary === 'openai' ? 'gemini' : 'openai';
      finalModel = finalProvider === 'openai' ? 'gpt-4o-mini' : 'gemini-2.0-flash';
      chaosLog = `Chaos Hook Active: Simulated 503 failure on ${primary} → Exponential backoff retry → Automatic fallback to ${finalProvider} succeeded.`;
    }

    const fullText = toolsEnabled
      ? `Tool call invoked: get_order_details({"order_id": "ORD-1001"})\n\nOrder ORD-1001 (Delivered) currently has refund status: Processing. Expected credit in 3–5 business days.`
      : `Your refund for order ORD-1001 is currently being processed. Our records show the order was delivered and the refund was initiated. Please allow 3–5 business days for the amount to reflect in your original payment method.`;

    const traceId = `tr_${Math.random().toString(36).slice(2, 7)}`;
    const latencyMs = fallbackTriggered ? 1040 : 680;
    const costInr = finalProvider === 'openai' ? 0.06 : 0.03;

    const resultObj = {
      traceId,
      text: stream ? '' : fullText,
      fullText,
      provider: finalProvider,
      model: finalModel,
      inputTokens: 142,
      outputTokens: 64,
      costInr,
      latencyMs,
      gatewayOverheadMs: 17,
      cache: 'MISS',
      fallback: fallbackTriggered,
      chaosLog,
      piiRedacted: hasPhone,
      redactedPrompt,
      headers: {
        'x-tomato-trace-id': traceId,
        'x-tomato-provider': finalProvider,
        'x-tomato-cache': 'MISS',
        'x-tomato-fallback': String(fallbackTriggered),
        ...(chaosHeader !== 'none' ? { 'x-tomato-chaos': chaosHeader } : {})
      }
    };

    setResponseState(resultObj);

    const finishTrace = () => {
      setIsStreaming(false);
      onTraceCreated({
        id: traceId,
        timestamp: new Date().toISOString().replace('T', ' ').slice(0, 19),
        team: selectedTeam?.name || 'Customer Support',
        model: finalModel,
        requestedModel: model,
        provider: finalProvider,
        inputTokens: 142,
        outputTokens: 64,
        costInr,
        latencyMs,
        gatewayOverheadMs: 17,
        cache: 'MISS',
        fallback: fallbackTriggered,
        fallbackReason: chaosLog,
        status: '200 OK',
        piiRedacted: hasPhone,
        redactedTypes: hasPhone ? ['PHONE'] : [],
        promptSnippet: redactedPrompt,
        responseSnippet: fullText
      });
    };

    if (stream) {
      const words = fullText.split(' ');
      let idx = 0;
      const interval = setInterval(() => {
        idx += 3;
        setResponseState((prev) =>
          prev ? { ...prev, text: words.slice(0, idx).join(' ') } : prev
        );
        if (idx >= words.length) {
          clearInterval(interval);
          finishTrace();
        }
      }, 45);
    } else {
      setTimeout(finishTrace, 350);
    }
  };

  return (
    <div className="space-y-4">
      <SectionHeader
        title="Gateway Playground"
        subtitle="Test your OpenAI-compatible gateway directly from the platform. Simulated execution for blueprint validation."
        actions={
          <Badge variant="info">POST /v1/chat/completions</Badge>
        }
      />

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* LEFT PANEL: Request Configuration */}
        <Card className="lg:col-span-3 p-4 space-y-3.5 h-fit">
          <h3 className="text-[13px] font-semibold text-[#252525] border-b border-[#F0F0F0] pb-2">
            Request Configuration
          </h3>

          <div>
            <label className="block text-[11px] font-medium text-[#737373] mb-1">Team</label>
            <select
              value={selectedTeamId}
              onChange={(e) => setSelectedTeamId(e.target.value)}
              className="w-full text-[12px] border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white"
            >
              {teams.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name} ({t.policy})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-medium text-[#737373] mb-1">API Key (Bearer)</label>
            <select
              value={selectedKeyId}
              onChange={(e) => setSelectedKeyId(e.target.value)}
              className="w-full text-[12px] border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white"
            >
              {apiKeys.filter((k) => k.status === 'Active').map((k) => (
                <option key={k.id} value={k.id}>
                  {k.name} ({k.prefix.slice(-4)})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-medium text-[#737373] mb-1">Model</label>
            <select
              value={model}
              onChange={(e) => setModel(e.target.value)}
              className="w-full text-[12px] border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white"
            >
              <option value="auto">auto (Route by Team Policy)</option>
              <option value="gpt-4o-mini">gpt-4o-mini (OpenAI)</option>
              <option value="gpt-4o">gpt-4o (OpenAI)</option>
              <option value="gemini-2.0-flash">gemini-2.0-flash (Gemini)</option>
            </select>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-[11px] font-medium text-[#737373] mb-1">
                Temp: {temperature}
              </label>
              <input
                type="range"
                min="0"
                max="1"
                step="0.1"
                value={temperature}
                onChange={(e) => setTemperature(e.target.value)}
                className="w-full accent-[#D93636]"
              />
            </div>
            <div>
              <label className="block text-[11px] font-medium text-[#737373] mb-1">Max Tokens</label>
              <input
                type="number"
                value={maxTokens}
                onChange={(e) => setMaxTokens(e.target.value)}
                className="w-full text-[12px] border border-[#E0E0E0] rounded-md px-2 py-1"
              />
            </div>
          </div>

          <div className="space-y-2 pt-1">
            <label className="flex items-center justify-between text-[12px] cursor-pointer">
              <span className="text-[#252525]">Streaming (SSE)</span>
              <input
                type="checkbox"
                checked={stream}
                onChange={(e) => setStream(e.target.checked)}
                className="accent-[#D93636]"
              />
            </label>
            <label className="flex items-center justify-between text-[12px] cursor-pointer">
              <span className="text-[#252525]">Enable Tool Calling</span>
              <input
                type="checkbox"
                checked={toolsEnabled}
                onChange={(e) => setToolsEnabled(e.target.checked)}
                className="accent-[#D93636]"
              />
            </label>
          </div>

          {/* CHAOS TESTING SECTION */}
          <div className="pt-3 border-t border-[#E8E8E8]">
            <div className="flex items-center gap-1.5 mb-1.5">
              <Zap className="w-3.5 h-3.5 text-[#D93636]" />
              <span className="text-[12px] font-semibold text-[#252525]">Chaos Testing Hook</span>
            </div>
            <p className="text-[11px] text-[#737373] mb-2">
              Injects <code className="bg-[#F7F7F7] px-1 rounded">X-Tomato-Chaos</code> header to force provider failure and test fallback.
            </p>
            <select
              value={chaosHeader}
              onChange={(e) => setChaosHeader(e.target.value)}
              className="w-full text-[12px] border border-[#FAD4D4] bg-[#FFF1F1] text-[#B92C2C] font-medium rounded-md px-2.5 py-1.5"
            >
              <option value="none">None (Normal Routing)</option>
              <option value="fail-provider=openai">fail-provider=openai</option>
              <option value="fail-provider=gemini">fail-provider=gemini</option>
            </select>
          </div>
        </Card>

        {/* CENTRE PANEL: Request Editor */}
        <Card className="lg:col-span-5 p-4 flex flex-col gap-3">
          <div className="flex items-center justify-between border-b border-[#F0F0F0] pb-2">
            <h3 className="text-[13px] font-semibold text-[#252525]">Messages & Request Payload</h3>
            <button
              onClick={() => setMessages([...messages, { role: 'user', content: '' }])}
              className="text-[11px] font-medium text-[#D93636] hover:underline flex items-center gap-1"
            >
              <Plus className="w-3 h-3" /> Add Message
            </button>
          </div>

          <div className="space-y-2.5 max-h-60 overflow-y-auto pr-1">
            {messages.map((m, idx) => (
              <div key={idx} className="border border-[#E8E8E8] rounded-md p-2.5 bg-[#FAFAFA]">
                <div className="flex items-center justify-between mb-1.5">
                  <select
                    value={m.role}
                    onChange={(e) => {
                      const next = [...messages];
                      next[idx].role = e.target.value;
                      setMessages(next);
                    }}
                    className="text-[11px] font-semibold uppercase bg-white border border-[#E0E0E0] rounded px-1.5 py-0.5"
                  >
                    <option value="system">system</option>
                    <option value="user">user</option>
                    <option value="assistant">assistant</option>
                  </select>
                  {messages.length > 1 && (
                    <button
                      onClick={() => setMessages(messages.filter((_, i) => i !== idx))}
                      className="text-[#737373] hover:text-[#DC2626]"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>
                <textarea
                  rows={2}
                  value={m.content}
                  onChange={(e) => {
                    const next = [...messages];
                    next[idx].content = e.target.value;
                    setMessages(next);
                  }}
                  className="w-full text-[12px] bg-white border border-[#E8E8E8] rounded p-2 focus:outline-none focus:border-[#D93636]"
                />
              </div>
            ))}
          </div>

          <div>
            <div className="text-[11px] font-semibold text-[#737373] mb-1">
              POST /v1/chat/completions
            </div>
            <pre className="text-[11px] font-mono bg-[#F7F7F7] border border-[#E8E8E8] rounded-md p-3 overflow-x-auto max-h-44 text-[#252525]">
              {JSON.stringify(requestPayload, null, 2)}
            </pre>
          </div>

          <div className="flex items-center gap-2 pt-1 flex-wrap">
            <Button variant="primary" size="sm" onClick={runSimulation} disabled={isStreaming}>
              <Play className="w-3.5 h-3.5" /> {isStreaming ? 'Streaming...' : 'Send Request'}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                navigator.clipboard?.writeText(JSON.stringify(requestPayload, null, 2));
                notify('Request JSON copied to clipboard.');
              }}
            >
              <Copy className="w-3.5 h-3.5" /> Copy JSON
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setResponseState(null);
                setChaosHeader('none');
              }}
            >
              Reset
            </Button>
          </div>
        </Card>

        {/* RIGHT PANEL: Response Inspector */}
        <Card className="lg:col-span-4 p-4 flex flex-col gap-3">
          <div className="flex items-center justify-between border-b border-[#F0F0F0] pb-2">
            <h3 className="text-[13px] font-semibold text-[#252525]">Response Inspector</h3>
            {responseState && (
              <Badge variant={responseState.fallback ? 'warning' : 'success'}>
                {responseState.fallback ? 'Fallback Succeeded' : '200 OK'}
              </Badge>
            )}
          </div>

          {/* Tabs */}
          <div className="flex border-b border-[#E8E8E8] gap-4 text-[12px]">
            {['response', 'json', 'headers', 'trace'].map((tab) => (
              <button
                key={tab}
                onClick={() => setInspectorTab(tab)}
                className={`pb-2 font-medium capitalize border-b-2 transition-colors ${
                  inspectorTab === tab
                    ? 'border-[#D93636] text-[#D93636]'
                    : 'border-transparent text-[#737373] hover:text-[#252525]'
                }`}
              >
                {tab === 'json' ? 'Raw JSON' : tab}
              </button>
            ))}
          </div>

          {!responseState ? (
            <div className="flex-1 flex flex-col items-center justify-center text-center py-12 text-[#737373]">
              <Terminal className="w-7 h-7 mb-2 text-[#D4D4D4]" />
              <p className="text-[13px] font-medium text-[#252525]">Ready to test gateway</p>
              <p className="text-[12px] mt-1 max-w-xs">
                Click Send Request to simulate SSE streaming, PII redaction, and optional Chaos fallback.
              </p>
            </div>
          ) : (
            <div className="space-y-3 flex-1 flex flex-col">
              {/* Chaos Simulation Banner */}
              {responseState.chaosLog && (
                <div className="p-2.5 rounded-md bg-[#FFFBEB] border border-[#FDE68A] text-[11px] text-[#92400E]">
                  <div className="font-semibold mb-0.5">Chaos Fallback Lifecycle</div>
                  {responseState.chaosLog}
                </div>
              )}

              {responseState.piiRedacted && (
                <div className="p-2 rounded-md bg-[#EFF6FF] border border-[#BFDBFE] text-[11px] text-[#1E40AF]">
                  Guardrail active: Phone number redacted before upstream call & trace log.
                </div>
              )}

              {inspectorTab === 'response' && (
                <div className="p-3 bg-[#FAFAFA] border border-[#E8E8E8] rounded-md text-[13px] text-[#252525] whitespace-pre-wrap min-h-[120px]">
                  {responseState.text}
                  {isStreaming && <span className="inline-block w-1.5 h-3.5 bg-[#D93636] ml-1 align-middle" />}
                </div>
              )}

              {inspectorTab === 'json' && (
                <pre className="text-[11px] font-mono bg-[#F7F7F7] border border-[#E8E8E8] rounded-md p-3 overflow-x-auto">
                  {JSON.stringify(
                    {
                      id: `chatcmpl_${responseState.traceId}`,
                      object: 'chat.completion',
                      model: responseState.model,
                      choices: [{ index: 0, message: { role: 'assistant', content: responseState.fullText }, finish_reason: 'stop' }],
                      usage: {
                        prompt_tokens: responseState.inputTokens,
                        completion_tokens: responseState.outputTokens,
                        total_tokens: responseState.inputTokens + responseState.outputTokens
                      }
                    },
                    null,
                    2
                  )}
                </pre>
              )}

              {inspectorTab === 'headers' && (
                <pre className="text-[11px] font-mono bg-[#F7F7F7] border border-[#E8E8E8] rounded-md p-3 overflow-x-auto">
                  {JSON.stringify(responseState.headers, null, 2)}
                </pre>
              )}

              {inspectorTab === 'trace' && (
                <div className="space-y-2 text-[12px]">
                  <div className="flex justify-between py-1 border-b border-[#F0F0F0]">
                    <span className="text-[#737373]">Trace ID</span>
                    <span className="font-mono font-medium">{responseState.traceId}</span>
                  </div>
                  <div className="flex justify-between py-1 border-b border-[#F0F0F0]">
                    <span className="text-[#737373]">Gateway Overhead</span>
                    <span className="font-medium text-[#16803C]">{responseState.gatewayOverheadMs} ms</span>
                  </div>
                  <Button
                    variant="secondary"
                    size="sm"
                    className="w-full mt-2"
                    onClick={() => onInspectTrace(responseState.traceId)}
                  >
                    Open Full Trace Inspector →
                  </Button>
                </div>
              )}

              {/* Metrics Grid */}
              <div className="grid grid-cols-2 gap-2 pt-2 border-t border-[#F0F0F0] text-[12px] mt-auto">
                <div className="p-2 bg-[#FAFAFA] rounded border border-[#EFEFEF]">
                  <div className="text-[10px] text-[#737373]">Selected Provider</div>
                  <div className="font-semibold capitalize">{responseState.provider} ({responseState.model})</div>
                </div>
                <div className="p-2 bg-[#FAFAFA] rounded border border-[#EFEFEF]">
                  <div className="text-[10px] text-[#737373]">Latency / Overhead</div>
                  <div className="font-semibold">{responseState.latencyMs} ms ({responseState.gatewayOverheadMs} ms GW)</div>
                </div>
                <div className="p-2 bg-[#FAFAFA] rounded border border-[#EFEFEF]">
                  <div className="text-[10px] text-[#737373]">Tokens (In / Out)</div>
                  <div className="font-semibold">{responseState.inputTokens} / {responseState.outputTokens}</div>
                </div>
                <div className="p-2 bg-[#FAFAFA] rounded border border-[#EFEFEF]">
                  <div className="text-[10px] text-[#737373]">Est. Cost / Cache</div>
                  <div className="font-semibold">₹{responseState.costInr.toFixed(2)} · {responseState.cache}</div>
                </div>
              </div>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}

// ============================================================================
// SCREEN 03 — TEAMS MANAGEMENT (List + Create Modal + Detail View)
// ============================================================================

function TeamsScreen({ teams, setTeams, apiKeys, selectedTeamId, setSelectedTeamId, notify }) {
  const [showModal, setShowModal] = useState(false);
  const [detailTab, setDetailTab] = useState('overview');
  const [form, setForm] = useState({
    name: '',
    description: '',
    owner: '',
    rpm: 120,
    tokenBudget: 10000000,
    monthlyBudgetInr: 10000,
    blockedTopics: 'gambling, violence',
    policy: 'CHEAPEST'
  });

  const activeTeam = teams.find((t) => t.id === selectedTeamId);

  const handleCreate = (e) => {
    e.preventDefault();
    if (!form.name.trim()) return;
    const newTeam = {
      id: `tm_${Math.random().toString(36).slice(2, 6)}`,
      name: form.name.trim(),
      description: form.description || 'Internal Tomato product team.',
      owner: form.owner || 'Platform Admin',
      apiKeysCount: 1,
      requests: 0,
      tokens: 0,
      monthlyBudgetInr: Number(form.monthlyBudgetInr) || 5000,
      currentSpendInr: 0,
      rpm: Number(form.rpm) || 60,
      tokenBudget: Number(form.tokenBudget) || 5000000,
      policy: form.policy,
      blockedTopics: form.blockedTopics.split(',').map((s) => s.trim()).filter(Boolean),
      status: 'Active'
    };
    setTeams([newTeam, ...teams]);
    setShowModal(false);
    setForm({ name: '', description: '', owner: '', rpm: 120, tokenBudget: 10000000, monthlyBudgetInr: 10000, blockedTopics: 'gambling, violence', policy: 'CHEAPEST' });
    notify(`Team "${newTeam.name}" created with default routing policy ${newTeam.policy}.`);
  };

  if (activeTeam) {
    const teamKeys = apiKeys.filter((k) => k.teamId === activeTeam.id);
    const pct = Math.round((activeTeam.currentSpendInr / activeTeam.monthlyBudgetInr) * 100);
    return (
      <div className="space-y-4">
        <div className="flex items-center gap-2 text-[12px] text-[#737373]">
          <button onClick={() => setSelectedTeamId(null)} className="hover:text-[#D93636] font-medium">
            ← Back to Teams
          </button>
          <span>/</span>
          <span className="text-[#252525] font-medium">{activeTeam.name}</span>
        </div>

        <SectionHeader
          title={activeTeam.name}
          subtitle={`${activeTeam.description} · Owner: ${activeTeam.owner} · ID: ${activeTeam.id}`}
          actions={
            <Badge variant={activeTeam.status === 'Active' ? 'success' : activeTeam.status === 'Suspended' ? 'error' : 'warning'}>
              {activeTeam.status}
            </Badge>
          }
        />

        <div className="flex border-b border-[#E8E8E8] gap-5 text-[13px] overflow-x-auto">
          {['overview', 'keys', 'budgets', 'routing'].map((tab) => (
            <button
              key={tab}
              onClick={() => setDetailTab(tab)}
              className={`pb-2.5 font-medium capitalize border-b-2 whitespace-nowrap ${
                detailTab === tab
                  ? 'border-[#D93636] text-[#D93636]'
                  : 'border-transparent text-[#737373] hover:text-[#252525]'
              }`}
            >
              {tab === 'keys' ? 'API Keys' : tab === 'routing' ? 'Routing Policy' : tab}
            </button>
          ))}
        </div>

        {detailTab === 'overview' && (
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3.5">
            <KpiCard label="Total Requests" value={activeTeam.requests.toLocaleString('en-IN')} />
            <KpiCard label="Current Spend" value={`₹${activeTeam.currentSpendInr.toLocaleString('en-IN')}`} subtext={`of ₹${activeTeam.monthlyBudgetInr.toLocaleString('en-IN')} (${pct}%)`} />
            <KpiCard label="Rate Limit" value={`${activeTeam.rpm} RPM`} subtext="Per-key enforcement" />
            <KpiCard label="Routing Policy" value={activeTeam.policy} subtext="Applied to model: auto" />
          </div>
        )}

        {detailTab === 'keys' && (
          <Card className="p-4">
            <h3 className="text-[13px] font-semibold mb-3">Team API Keys ({teamKeys.length})</h3>
            {teamKeys.length === 0 ? (
              <p className="text-[12px] text-[#737373]">No active keys listed for this team in demo dataset.</p>
            ) : (
              <div className="space-y-2">
                {teamKeys.map((k) => (
                  <div key={k.id} className="flex items-center justify-between p-2.5 border border-[#E8E8E8] rounded-md text-[12px]">
                    <div>
                      <div className="font-medium">{k.name}</div>
                      <div className="font-mono text-[#737373]">{k.prefix}</div>
                    </div>
                    <Badge variant={k.status === 'Active' ? 'success' : 'error'}>{k.status}</Badge>
                  </div>
                ))}
              </div>
            )}
          </Card>
        )}

        {detailTab === 'budgets' && (
          <Card className="p-4 max-w-lg space-y-3">
            <h3 className="text-[13px] font-semibold">Team Budget & Limits</h3>
            <div className="text-[12px] space-y-2">
              <div className="flex justify-between">
                <span className="text-[#737373]">Monthly INR Cap</span>
                <span className="font-medium">₹{activeTeam.monthlyBudgetInr.toLocaleString('en-IN')}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#737373]">Token Budget</span>
                <span className="font-medium">{(activeTeam.tokenBudget / 1000000).toFixed(1)}M tokens</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#737373]">Blocked Topics</span>
                <span className="font-medium">{activeTeam.blockedTopics.join(', ')}</span>
              </div>
            </div>
          </Card>
        )}

        {detailTab === 'routing' && (
          <Card className="p-4 max-w-lg space-y-3">
            <h3 className="text-[13px] font-semibold">Active Routing Policy</h3>
            <select
              value={activeTeam.policy}
              onChange={(e) => {
                setTeams(teams.map((t) => (t.id === activeTeam.id ? { ...t, policy: e.target.value } : t)));
                notify(`Updated ${activeTeam.name} routing policy to ${e.target.value}.`);
              }}
              className="w-full text-[13px] border border-[#E0E0E0] rounded-md px-3 py-2 bg-white"
            >
              <option value="CHEAPEST">CHEAPEST — Lowest-cost eligible model</option>
              <option value="FASTEST">FASTEST — Lowest measured p50 latency</option>
              <option value="BEST_QUALITY">BEST_QUALITY — Highest capability model</option>
            </select>
          </Card>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Teams"
        subtitle="Manage internal teams and their access to the Tomato AI platform."
        actions={
          <Button variant="primary" size="sm" onClick={() => setShowModal(true)}>
            <Plus className="w-3.5 h-3.5" /> Create Team
          </Button>
        }
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
        <KpiCard label="Total Teams" value="40" subtext="Showing 7 representative teams" />
        <KpiCard label="Active Teams" value="36" trend="90%" trendPositive />
        <KpiCard label="Suspended Teams" value="2" subtext="Budget limit exceeded" />
        <KpiCard label="Teams Near Budget Limit" value="5" subtext=">80% monthly spend" />
      </div>

      <Card className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-[#E8E8E8] bg-[#FAFAFA] text-[11px] font-semibold text-[#737373] uppercase">
                <th className="py-2.5 px-4">Team Name</th>
                <th className="py-2.5 px-4">Team ID</th>
                <th className="py-2.5 px-4">Owner</th>
                <th className="py-2.5 px-4">Keys</th>
                <th className="py-2.5 px-4">Requests</th>
                <th className="py-2.5 px-4">Monthly Budget</th>
                <th className="py-2.5 px-4">Current Spend</th>
                <th className="py-2.5 px-4">Status</th>
                <th className="py-2.5 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#F0F0F0] text-[13px]">
              {teams.map((t) => (
                <tr key={t.id} className="hover:bg-[#FAFAFA]">
                  <td className="py-2.5 px-4 font-medium text-[#252525]">{t.name}</td>
                  <td className="py-2.5 px-4 font-mono text-[12px] text-[#737373]">{t.id}</td>
                  <td className="py-2.5 px-4 text-[#525252]">{t.owner}</td>
                  <td className="py-2.5 px-4">{t.apiKeysCount}</td>
                  <td className="py-2.5 px-4">{(t.requests / 1000).toFixed(0)}K</td>
                  <td className="py-2.5 px-4">₹{t.monthlyBudgetInr.toLocaleString('en-IN')}</td>
                  <td className="py-2.5 px-4 font-medium">₹{t.currentSpendInr.toLocaleString('en-IN')}</td>
                  <td className="py-2.5 px-4">
                    <Badge variant={t.status === 'Active' ? 'success' : t.status === 'Suspended' ? 'error' : 'warning'}>
                      {t.status}
                    </Badge>
                  </td>
                  <td className="py-2.5 px-4 text-right">
                    <button
                      onClick={() => setSelectedTeamId(t.id)}
                      className="text-[12px] font-medium text-[#D93636] hover:underline"
                    >
                      Inspect →
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Create Team Modal */}
      {showModal && (
        <div className="fixed inset-0 z-50 bg-black/30 flex items-center justify-center p-4">
          <Card className="w-full max-w-lg p-5">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-[15px] font-semibold text-[#252525]">Create New Team</h3>
              <button onClick={() => setShowModal(false)} className="text-[#737373] hover:text-[#252525]">
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleCreate} className="space-y-3 text-[12px]">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block font-medium text-[#525252] mb-1">Team Name *</label>
                  <input
                    required
                    value={form.name}
                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                    placeholder="e.g. Payments Risk"
                    className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <label className="block font-medium text-[#525252] mb-1">Team Owner</label>
                  <input
                    value={form.owner}
                    onChange={(e) => setForm({ ...form, owner: e.target.value })}
                    placeholder="e.g. Nisha Gupta"
                    className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5"
                  />
                </div>
              </div>
              <div>
                <label className="block font-medium text-[#525252] mb-1">Description</label>
                <input
                  value={form.description}
                  onChange={(e) => setForm({ ...form, description: e.target.value })}
                  placeholder="Primary AI workloads for this team"
                  className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5"
                />
              </div>
              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="block font-medium text-[#525252] mb-1">RPM Limit</label>
                  <input
                    type="number"
                    value={form.rpm}
                    onChange={(e) => setForm({ ...form, rpm: e.target.value })}
                    className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <label className="block font-medium text-[#525252] mb-1">INR Budget (₹)</label>
                  <input
                    type="number"
                    value={form.monthlyBudgetInr}
                    onChange={(e) => setForm({ ...form, monthlyBudgetInr: e.target.value })}
                    className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <label className="block font-medium text-[#525252] mb-1">Routing Policy</label>
                  <select
                    value={form.policy}
                    onChange={(e) => setForm({ ...form, policy: e.target.value })}
                    className="w-full border border-[#E0E0E0] rounded-md px-2 py-1.5 bg-white"
                  >
                    <option value="CHEAPEST">CHEAPEST</option>
                    <option value="FASTEST">FASTEST</option>
                    <option value="BEST_QUALITY">BEST_QUALITY</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="block font-medium text-[#525252] mb-1">Blocked Topics (comma-separated)</label>
                <input
                  value={form.blockedTopics}
                  onChange={(e) => setForm({ ...form, blockedTopics: e.target.value })}
                  className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5"
                />
              </div>
              <div className="flex justify-end gap-2 pt-3 border-t border-[#F0F0F0]">
                <Button variant="secondary" size="sm" onClick={() => setShowModal(false)}>Cancel</Button>
                <Button variant="primary" size="sm" type="submit">Create Team</Button>
              </div>
            </form>
          </Card>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// SCREEN 04 — API KEY MANAGEMENT
// ============================================================================

function ApiKeysScreen({ apiKeys, setApiKeys, teams, notify, setConfirmDialog }) {
  const [showModal, setShowModal] = useState(false);
  const [generatedKey, setGeneratedKey] = useState(null);
  const [form, setForm] = useState({ name: '', teamId: teams[0]?.id || '', expiration: '90 days' });

  const handleGenerate = (e) => {
    e.preventDefault();
    if (!form.name.trim()) return;
    const team = teams.find((t) => t.id === form.teamId) || teams[0];
    const suffix = Math.random().toString(36).slice(2, 6);
    const fullSecret = `tomato_live_${Math.random().toString(36).slice(2, 14)}${suffix}`;
    const newEntry = {
      id: `key_${Date.now()}`,
      name: form.name.trim(),
      teamId: team.id,
      teamName: team.name,
      prefix: `tomato_live_••••••••••${suffix}`,
      createdAt: new Date().toISOString().slice(0, 10),
      lastUsed: 'Never',
      requests: 0,
      rpmLimit: team.rpm,
      status: 'Active'
    };
    setApiKeys([newEntry, ...apiKeys]);
    setGeneratedKey(fullSecret);
    setForm({ name: '', teamId: teams[0]?.id || '', expiration: '90 days' });
  };

  return (
    <div className="space-y-5">
      <SectionHeader
        title="API Keys"
        subtitle="Create, rotate and revoke Bearer access credentials for internal applications."
        actions={
          <Button variant="primary" size="sm" onClick={() => { setGeneratedKey(null); setShowModal(true); }}>
            <Plus className="w-3.5 h-3.5" /> Generate API Key
          </Button>
        }
      />

      <Card className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-[#E8E8E8] bg-[#FAFAFA] text-[11px] font-semibold text-[#737373] uppercase">
                <th className="py-2.5 px-4">Key Name</th>
                <th className="py-2.5 px-4">Team</th>
                <th className="py-2.5 px-4">Key Prefix</th>
                <th className="py-2.5 px-4">Created</th>
                <th className="py-2.5 px-4">Last Used</th>
                <th className="py-2.5 px-4">Requests</th>
                <th className="py-2.5 px-4">Status</th>
                <th className="py-2.5 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#F0F0F0] text-[13px]">
              {apiKeys.map((k) => (
                <tr key={k.id} className="hover:bg-[#FAFAFA]">
                  <td className="py-2.5 px-4 font-medium text-[#252525]">{k.name}</td>
                  <td className="py-2.5 px-4 text-[#525252]">{k.teamName}</td>
                  <td className="py-2.5 px-4 font-mono text-[12px] text-[#525252]">{k.prefix}</td>
                  <td className="py-2.5 px-4 text-[#737373]">{k.createdAt}</td>
                  <td className="py-2.5 px-4 text-[#737373]">{k.lastUsed}</td>
                  <td className="py-2.5 px-4">{k.requests.toLocaleString('en-IN')}</td>
                  <td className="py-2.5 px-4">
                    <Badge variant={k.status === 'Active' ? 'success' : 'error'}>{k.status}</Badge>
                  </td>
                  <td className="py-2.5 px-4 text-right space-x-2">
                    <button
                      onClick={() => {
                        navigator.clipboard?.writeText(k.prefix);
                        notify('Masked prefix copied (full key is only visible at creation).', 'info');
                      }}
                      className="text-[12px] text-[#525252] hover:text-[#252525]"
                    >
                      Copy
                    </button>
                    {k.status === 'Active' && (
                      <button
                        onClick={() =>
                          setConfirmDialog({
                            title: 'Revoke API Key?',
                            message: `Revoking "${k.name}" will immediately return 401 Unauthorized for any service using this key.`,
                            confirmLabel: 'Revoke Key',
                            onConfirm: () => {
                              setApiKeys(apiKeys.map((item) => (item.id === k.id ? { ...item, status: 'Revoked' } : item)));
                              notify(`Key "${k.name}" revoked.`);
                            }
                          })
                        }
                        className="text-[12px] text-[#DC2626] hover:underline"
                      >
                        Revoke
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {showModal && (
        <div className="fixed inset-0 z-50 bg-black/30 flex items-center justify-center p-4">
          <Card className="w-full max-w-md p-5">
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-[15px] font-semibold">Generate New API Key</h3>
              <button onClick={() => setShowModal(false)} className="text-[#737373]">
                <X className="w-4 h-4" />
              </button>
            </div>

            {generatedKey ? (
              <div className="space-y-3">
                <div className="p-3 rounded-md bg-[#FFFBEB] border border-[#FDE68A] text-[12px] text-[#92400E] flex items-start gap-2">
                  <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                  <span>Full API key is displayed only once when generated. Store it securely in your secrets manager.</span>
                </div>
                <div className="flex items-center gap-2">
                  <code className="flex-1 bg-[#F7F7F7] border border-[#E8E8E8] rounded px-3 py-2 text-[12px] font-mono break-all">
                    {generatedKey}
                  </code>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => {
                      navigator.clipboard?.writeText(generatedKey);
                      notify('API key copied to clipboard.');
                    }}
                  >
                    <Copy className="w-3.5 h-3.5" />
                  </Button>
                </div>
                <div className="flex justify-end pt-2">
                  <Button variant="primary" size="sm" onClick={() => setShowModal(false)}>Done</Button>
                </div>
              </div>
            ) : (
              <form onSubmit={handleGenerate} className="space-y-3 text-[12px]">
                <div>
                  <label className="block font-medium text-[#525252] mb-1">Key Name *</label>
                  <input
                    required
                    value={form.name}
                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                    placeholder="e.g. Refund Agent Staging"
                    className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <label className="block font-medium text-[#525252] mb-1">Team</label>
                  <select
                    value={form.teamId}
                    onChange={(e) => setForm({ ...form, teamId: e.target.value })}
                    className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white"
                  >
                    {teams.map((t) => (
                      <option key={t.id} value={t.id}>{t.name}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block font-medium text-[#525252] mb-1">Expiration</label>
                  <select
                    value={form.expiration}
                    onChange={(e) => setForm({ ...form, expiration: e.target.value })}
                    className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white"
                  >
                    <option>30 days</option>
                    <option>90 days</option>
                    <option>1 year</option>
                    <option>Never</option>
                  </select>
                </div>
                <div className="flex justify-end gap-2 pt-3 border-t border-[#F0F0F0]">
                  <Button variant="secondary" size="sm" onClick={() => setShowModal(false)}>Cancel</Button>
                  <Button variant="primary" size="sm" type="submit">Generate Key</Button>
                </div>
              </form>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// SCREEN 05 — PROVIDERS & ROUTING (+ Circuit Breaker State Machine)
// ============================================================================

function ProvidersScreen({ circuitBreakers, setCircuitBreakers, notify }) {
  const [selectedPolicy, setSelectedPolicy] = useState('FASTEST');

  const cycleCircuit = (provider) => {
    const order = ['CLOSED', 'OPEN', 'HALF-OPEN'];
    const current = circuitBreakers[provider].state;
    const next = order[(order.indexOf(current) + 1) % order.length];
    setCircuitBreakers({
      ...circuitBreakers,
      [provider]: {
        ...circuitBreakers[provider],
        state: next,
        failures: next === 'OPEN' ? 5 : next === 'HALF-OPEN' ? 2 : 0
      }
    });
    notify(`Simulated ${provider.toUpperCase()} circuit breaker → ${next}`, 'info');
  };

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Providers & Routing"
        subtitle="Manage LLM provider adapters, routing policies, automatic fallbacks, and circuit breakers."
      />

      {/* Provider Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {[
          { key: 'openai', name: 'OpenAI', models: ['gpt-4o', 'gpt-4o-mini'], latency: '780 ms', reqs: '1.38M', spend: '₹30,930' },
          { key: 'gemini', name: 'Google Gemini', models: ['gemini-2.0-flash', 'gemini-1.5-pro'], latency: '690 ms', reqs: '1.10M', spend: '₹17,360' }
        ].map((p) => {
          const cb = circuitBreakers[p.key];
          return (
            <Card key={p.key} className="p-4 space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Server className="w-4 h-4 text-[#D93636]" />
                  <span className="text-[15px] font-semibold">{p.name}</span>
                  <Badge variant="neutral">Demo Adapter</Badge>
                </div>
                <Badge variant={cb.state === 'CLOSED' ? 'success' : cb.state === 'HALF-OPEN' ? 'warning' : 'error'}>
                  CB: {cb.state}
                </Badge>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {p.models.map((m) => (
                  <span key={m} className="text-[11px] font-mono bg-[#F7F7F7] border border-[#E8E8E8] px-2 py-0.5 rounded">
                    {m}
                  </span>
                ))}
              </div>
              <div className="grid grid-cols-3 gap-2 pt-2 border-t border-[#F0F0F0] text-[12px]">
                <div>
                  <div className="text-[#737373]">Avg Latency</div>
                  <div className="font-semibold">{p.latency}</div>
                </div>
                <div>
                  <div className="text-[#737373]">Requests</div>
                  <div className="font-semibold">{p.reqs}</div>
                </div>
                <div>
                  <div className="text-[#737373]">7d Spend</div>
                  <div className="font-semibold">{p.spend}</div>
                </div>
              </div>
              <div className="flex items-center justify-between pt-2 border-t border-[#F0F0F0]">
                <span className="text-[11px] text-[#737373]">
                  Failures: {cb.failures}/{cb.threshold} · Recovery: {cb.timeoutSec}s
                </span>
                <Button variant="secondary" size="sm" onClick={() => cycleCircuit(p.key)}>
                  Simulate CB State
                </Button>
              </div>
            </Card>
          );
        })}
      </div>

      {/* Routing Policies */}
      <div>
        <h2 className="text-[14px] font-semibold text-[#252525] mb-3">Routing Policies (Applied when model: "auto")</h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {[
            { id: 'CHEAPEST', title: 'CHEAPEST', primary: 'gemini-2.0-flash', fallback: 'gpt-4o-mini', desc: 'Selects the lowest INR-per-1K-token eligible healthy model.' },
            { id: 'FASTEST', title: 'FASTEST', primary: 'gemini-2.0-flash', fallback: 'gpt-4o-mini', desc: 'Selects the healthy provider with lowest rolling p50 latency.' },
            { id: 'BEST_QUALITY', title: 'BEST QUALITY', primary: 'gpt-4o', fallback: 'gemini-1.5-pro', desc: 'Routes to flagship reasoning models for complex workflows.' }
          ].map((pol) => (
            <Card
              key={pol.id}
              className={`p-4 cursor-pointer transition-colors ${
                selectedPolicy === pol.id ? 'border-[#D93636] bg-[#FFF1F1]/40' : 'hover:border-[#D4D4D4]'
              }`}
            >
              <div onClick={() => setSelectedPolicy(pol.id)}>
                <div className="flex items-center justify-between mb-1.5">
                  <span className="text-[13px] font-bold text-[#252525]">{pol.title}</span>
                  {selectedPolicy === pol.id && <Badge variant="brand">Selected</Badge>}
                </div>
                <p className="text-[12px] text-[#737373] mb-3">{pol.desc}</p>
                <div className="text-[11px] space-y-1 bg-white border border-[#E8E8E8] rounded p-2">
                  <div><span className="text-[#737373]">Primary:</span> <span className="font-mono font-medium">{pol.primary}</span></div>
                  <div><span className="text-[#737373]">Fallback:</span> <span className="font-mono font-medium">{pol.fallback}</span></div>
                  <div><span className="text-[#737373]">Retries:</span> 2 (Exponential Backoff, 8s timeout)</div>
                </div>
              </div>
            </Card>
          ))}
        </div>
      </div>

      {/* Visual Routing & Circuit Breaker Diagram */}
      <Card className="p-4">
        <h3 className="text-[13px] font-semibold text-[#252525] mb-3">Hot-Path Resilience Flow</h3>
        <div className="flex flex-wrap items-center gap-2 text-[12px]">
          {[
            'Incoming Request',
            `Team Policy (${selectedPolicy})`,
            'Check Circuit Breaker',
            'Primary Provider',
            '429 / 5xx / Timeout?',
            'Fallback Provider',
            'Stream Response'
          ].map((step, idx, arr) => (
            <React.Fragment key={step}>
              <div className="px-3 py-1.5 rounded-md bg-[#FAFAFA] border border-[#E8E8E8] font-medium text-[#252525]">
                {step}
              </div>
              {idx < arr.length - 1 && <ArrowRight className="w-3.5 h-3.5 text-[#D93636]" />}
            </React.Fragment>
          ))}
        </div>
      </Card>
    </div>
  );
}

// ============================================================================
// SCREEN 06 — BUDGETS & USAGE
// ============================================================================

function BudgetsScreen({ teams, setTeams, traces, notify }) {
  const [editingTeam, setEditingTeam] = useState(null);
  const [newBudget, setNewBudget] = useState(10000);
  const [teamFilter, setTeamFilter] = useState('ALL');

  const totalSpend = teams.reduce((acc, t) => acc + t.currentSpendInr, 0);
  const totalBudget = teams.reduce((acc, t) => acc + t.monthlyBudgetInr, 0);
  const filteredTraces = teamFilter === 'ALL' ? traces : traces.filter((t) => t.team === teamFilter);

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Budgets & Usage"
        subtitle="Control AI expenditure across every internal team in INR (₹) with hard spend caps and token accounting."
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
        <KpiCard label="Total Spend (Shown Teams)" value={`₹${totalSpend.toLocaleString('en-IN')}`} />
        <KpiCard label="Monthly Budget Pool" value={`₹${totalBudget.toLocaleString('en-IN')}`} />
        <KpiCard label="Remaining Budget" value={`₹${Math.max(0, totalBudget - totalSpend).toLocaleString('en-IN')}`} />
        <KpiCard label="Total Tokens Accounted" value="39.7M" subtext="Matched to provider token counts" />
      </div>

      {/* Team Budgets Table */}
      <Card className="overflow-hidden">
        <div className="px-4 py-3 border-b border-[#E8E8E8]">
          <h2 className="text-[14px] font-semibold text-[#252525]">Team Budgets & Enforcement</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-[#E8E8E8] bg-[#FAFAFA] text-[11px] font-semibold text-[#737373] uppercase">
                <th className="py-2.5 px-4">Team</th>
                <th className="py-2.5 px-4">Monthly Budget</th>
                <th className="py-2.5 px-4">Current Spend</th>
                <th className="py-2.5 px-4">Remaining</th>
                <th className="py-2.5 px-4">Usage</th>
                <th className="py-2.5 px-4">Status</th>
                <th className="py-2.5 px-4 text-right">Edit</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#F0F0F0] text-[13px]">
              {teams.map((t) => {
                const pct = Math.round((t.currentSpendInr / t.monthlyBudgetInr) * 100);
                const status = pct >= 100 ? 'Exceeded' : pct >= 80 ? 'Critical' : pct >= 60 ? 'Warning' : 'Healthy';
                const variant = status === 'Exceeded' || status === 'Critical' ? 'error' : status === 'Warning' ? 'warning' : 'success';
                return (
                  <tr key={t.id} className="hover:bg-[#FAFAFA]">
                    <td className="py-2.5 px-4 font-medium">{t.name}</td>
                    <td className="py-2.5 px-4">₹{t.monthlyBudgetInr.toLocaleString('en-IN')}</td>
                    <td className="py-2.5 px-4 font-medium">₹{t.currentSpendInr.toLocaleString('en-IN')}</td>
                    <td className="py-2.5 px-4 text-[#525252]">₹{Math.max(0, t.monthlyBudgetInr - t.currentSpendInr).toLocaleString('en-IN')}</td>
                    <td className="py-2.5 px-4">
                      <div className="flex items-center gap-2">
                        <div className="w-24 h-1.5 bg-[#EFEFEF] rounded-full overflow-hidden">
                          <div
                            className={`h-full rounded-full ${pct >= 80 ? 'bg-[#D93636]' : pct >= 60 ? 'bg-[#D97706]' : 'bg-[#16803C]'}`}
                            style={{ width: `${Math.min(pct, 100)}%` }}
                          />
                        </div>
                        <span className="text-[12px]">{pct}%</span>
                      </div>
                    </td>
                    <td className="py-2.5 px-4"><Badge variant={variant}>{status}</Badge></td>
                    <td className="py-2.5 px-4 text-right">
                      <button
                        onClick={() => { setEditingTeam(t); setNewBudget(t.monthlyBudgetInr); }}
                        className="text-[12px] font-medium text-[#D93636] hover:underline"
                      >
                        Configure
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Usage Ledger */}
      <Card className="overflow-hidden">
        <div className="px-4 py-3 border-b border-[#E8E8E8] flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-[14px] font-semibold text-[#252525]">Usage Ledger</h2>
          <select
            value={teamFilter}
            onChange={(e) => setTeamFilter(e.target.value)}
            className="text-[12px] border border-[#E0E0E0] rounded-md px-2.5 py-1 bg-white"
          >
            <option value="ALL">All Teams</option>
            {teams.map((t) => <option key={t.id} value={t.name}>{t.name}</option>)}
          </select>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-[#E8E8E8] bg-[#FAFAFA] text-[11px] font-semibold text-[#737373] uppercase">
                <th className="py-2.5 px-4">Timestamp</th>
                <th className="py-2.5 px-4">Team</th>
                <th className="py-2.5 px-4">Model</th>
                <th className="py-2.5 px-4">Provider</th>
                <th className="py-2.5 px-4">In / Out Tokens</th>
                <th className="py-2.5 px-4">Cost (₹)</th>
                <th className="py-2.5 px-4">Request ID</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#F0F0F0] text-[12px]">
              {filteredTraces.map((tr) => (
                <tr key={tr.id} className="hover:bg-[#FAFAFA]">
                  <td className="py-2.5 px-4 text-[#737373]">{tr.timestamp}</td>
                  <td className="py-2.5 px-4 font-medium">{tr.team}</td>
                  <td className="py-2.5 px-4 font-mono">{tr.model}</td>
                  <td className="py-2.5 px-4 capitalize">{tr.provider}</td>
                  <td className="py-2.5 px-4">{tr.inputTokens} / {tr.outputTokens}</td>
                  <td className="py-2.5 px-4 font-medium">₹{tr.costInr.toFixed(2)}</td>
                  <td className="py-2.5 px-4 font-mono text-[#737373]">{tr.id}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {editingTeam && (
        <div className="fixed inset-0 z-50 bg-black/30 flex items-center justify-center p-4">
          <Card className="w-full max-w-sm p-5 space-y-4">
            <h3 className="text-[15px] font-semibold">Edit Budget · {editingTeam.name}</h3>
            <div className="text-[12px]">
              <label className="block font-medium text-[#525252] mb-1">Monthly INR Hard Limit (₹)</label>
              <input
                type="number"
                value={newBudget}
                onChange={(e) => setNewBudget(e.target.value)}
                className="w-full border border-[#E0E0E0] rounded-md px-3 py-2"
              />
            </div>
            <div className="flex justify-end gap-2">
              <Button variant="secondary" size="sm" onClick={() => setEditingTeam(null)}>Cancel</Button>
              <Button
                variant="primary"
                size="sm"
                onClick={() => {
                  setTeams(teams.map((t) => (t.id === editingTeam.id ? { ...t, monthlyBudgetInr: Number(newBudget) } : t)));
                  notify(`Updated ${editingTeam.name} monthly budget to ₹${Number(newBudget).toLocaleString('en-IN')}.`);
                  setEditingTeam(null);
                }}
              >
                Save Limit
              </Button>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// SCREEN 07 — SEMANTIC CACHE
// ============================================================================

function CacheScreen({ entries, setEntries, config, setConfig, notify, setConfirmDialog }) {
  return (
    <div className="space-y-5">
      <SectionHeader
        title="Semantic Cache"
        subtitle="Reduce AI costs and latency using embedding-based similarity lookup with strict team isolation."
        actions={
          <Button
            variant="danger"
            size="sm"
            onClick={() =>
              setConfirmDialog({
                title: 'Clear All Cached Entries?',
                message: 'This will flush all demonstration semantic cache entries across teams.',
                confirmLabel: 'Clear Cache',
                onConfirm: () => {
                  setEntries([]);
                  notify('Semantic cache cleared.');
                }
              })
            }
          >
            <Trash2 className="w-3.5 h-3.5" /> Clear Cache
          </Button>
        }
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
        <KpiCard label="Total Cache Hits" value="863,040" trend="+14.2%" trendPositive />
        <KpiCard label="Cache Misses" value="1,616,960" />
        <KpiCard label="Cache Hit Rate" value="34.8%" subtext={`Threshold: ${config.similarityThreshold}`} />
        <KpiCard label="Est. Cost Saved" value="₹16,810" subtext="Last 7 days" />
      </div>

      {/* Visual Flow + Safety Note */}
      <Card className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-[13px] font-semibold">Semantic Lookup Pipeline</h3>
          <div className="flex gap-2">
            <Badge variant="success">Team-Isolated Vector Partition</Badge>
            <Badge variant="warning">Tool-Call & Dynamic Queries Bypassed</Badge>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-[12px]">
          {['User Query (PII Redacted)', 'Bypass if Tools / Dynamic?', 'Generate Embedding', 'Vector Search (team_id = X)', `Cosine >= ${config.similarityThreshold}?`, 'HIT (Serve ~25ms) / MISS (Call LLM)'].map((s, i, arr) => (
            <React.Fragment key={s}>
              <span className="px-2.5 py-1 rounded bg-[#FAFAFA] border border-[#E8E8E8] font-medium">{s}</span>
              {i < arr.length - 1 && <ArrowRight className="w-3.5 h-3.5 text-[#D93636]" />}
            </React.Fragment>
          ))}
        </div>
      </Card>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Config */}
        <Card className="p-4 space-y-3 text-[12px]">
          <h3 className="text-[13px] font-semibold border-b border-[#F0F0F0] pb-2">Cache Configuration</h3>
          <label className="flex items-center justify-between">
            <span>Enable Semantic Cache</span>
            <input
              type="checkbox"
              checked={config.enabled}
              onChange={(e) => setConfig({ ...config, enabled: e.target.checked })}
              className="accent-[#D93636]"
            />
          </label>
          <div>
            <div className="flex justify-between mb-1">
              <span>Similarity Threshold</span>
              <span className="font-mono font-semibold text-[#D93636]">{config.similarityThreshold}</span>
            </div>
            <input
              type="range"
              min="0.80"
              max="0.99"
              step="0.01"
              value={config.similarityThreshold}
              onChange={(e) => setConfig({ ...config, similarityThreshold: Number(e.target.value) })}
              className="w-full accent-[#D93636]"
            />
          </div>
          <div>
            <label className="block mb-1">TTL (Minutes)</label>
            <input
              type="number"
              value={config.ttlMinutes}
              onChange={(e) => setConfig({ ...config, ttlMinutes: Number(e.target.value) })}
              className="w-full border border-[#E0E0E0] rounded px-2.5 py-1.5"
            />
          </div>
          <label className="flex items-center justify-between">
            <span>Strict Team Isolation</span>
            <input type="checkbox" checked={config.teamIsolation} readOnly className="accent-[#D93636]" />
          </label>
          <label className="flex items-center justify-between">
            <span>Skip Cache for Tool Calls</span>
            <input
              type="checkbox"
              checked={config.bypassToolCalls}
              onChange={(e) => setConfig({ ...config, bypassToolCalls: e.target.checked })}
              className="accent-[#D93636]"
            />
          </label>
          <Button variant="primary" size="sm" className="w-full" onClick={() => notify('Semantic cache policy saved.')}>
            Save Configuration
          </Button>
        </Card>

        {/* Cache Table */}
        <Card className="lg:col-span-2 overflow-hidden">
          <div className="px-4 py-3 border-b border-[#E8E8E8]">
            <h3 className="text-[13px] font-semibold">Cached Entries ({entries.length})</h3>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-[#E8E8E8] bg-[#FAFAFA] text-[11px] font-semibold text-[#737373] uppercase">
                  <th className="py-2.5 px-4">Original Query</th>
                  <th className="py-2.5 px-4">Team</th>
                  <th className="py-2.5 px-4">Similarity</th>
                  <th className="py-2.5 px-4">Model</th>
                  <th className="py-2.5 px-4 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F0F0F0] text-[12px]">
                {entries.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="py-8 text-center text-[#737373]">Cache is empty.</td>
                  </tr>
                ) : (
                  entries.map((e) => (
                    <tr key={e.id} className="hover:bg-[#FAFAFA]">
                      <td className="py-2.5 px-4 max-w-xs truncate font-medium">{e.query}</td>
                      <td className="py-2.5 px-4"><Badge variant="neutral">{e.team}</Badge></td>
                      <td className="py-2.5 px-4 font-mono text-[#16803C]">{e.similarity}</td>
                      <td className="py-2.5 px-4 font-mono">{e.model}</td>
                      <td className="py-2.5 px-4 text-right">
                        <button
                          onClick={() => {
                            setEntries(entries.filter((x) => x.id !== e.id));
                            notify('Cache entry invalidated.');
                          }}
                          className="text-[#DC2626] hover:underline"
                        >
                          Invalidate
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </div>
  );
}

// ============================================================================
// SCREEN 08 — GUARDRAILS & SECURITY
// ============================================================================

function GuardrailsScreen({ guardrails, setGuardrails, teams, setTeams, notify }) {
  const [sampleText, setSampleText] = useState(
    'My phone number is 9876543210, email is rahul@gmail.com, PAN is ABCDE1234F, and Aadhaar is 2345 6789 0123.'
  );
  const [selectedTeamId, setSelectedTeamId] = useState(teams[0]?.id || '');
  const [newTopic, setNewTopic] = useState('');

  const redactedText = useMemo(() => {
    let out = sampleText;
    if (guardrails.phone) out = out.replace(/\b[6-9]\d{9}\b/g, '[PHONE_REDACTED]');
    if (guardrails.email) out = out.replace(/[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}/g, '[EMAIL_REDACTED]');
    if (guardrails.pan) out = out.replace(/\b[A-Z]{5}[0-9]{4}[A-Z]\b/g, '[PAN_REDACTED]');
    if (guardrails.aadhaar) out = out.replace(/\b\d{4}\s?\d{4}\s?\d{4}\b/g, '[AADHAAR_REDACTED]');
    return out;
  }, [sampleText, guardrails]);

  const activeTeam = teams.find((t) => t.id === selectedTeamId) || teams[0];

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Guardrails & Security"
        subtitle="Protect customer PII before upstream LLM calls, enforce blocked topics, and validate JSON schemas."
      />

      {/* A. PII Redaction */}
      <Card className="p-4 space-y-4">
        <div className="flex items-center justify-between border-b border-[#F0F0F0] pb-2">
          <div>
            <h2 className="text-[14px] font-semibold">A. PII Redaction (Pre-Provider & Pre-Log)</h2>
            <p className="text-[12px] text-[#737373]">14,820 PII detections redacted in the last 7 days · 0 raw leaks in traces</p>
          </div>
          <Badge variant="success">Active on Hot Path</Badge>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-[12px]">
          {[
            { key: 'phone', label: 'Phone Number (IN)' },
            { key: 'email', label: 'Email Address' },
            { key: 'aadhaar', label: 'Aadhaar (12-digit)' },
            { key: 'pan', label: 'PAN Card Pattern' }
          ].map((rule) => (
            <label key={rule.key} className="flex items-center justify-between p-2.5 border border-[#E8E8E8] rounded-md bg-[#FAFAFA] cursor-pointer">
              <span className="font-medium">{rule.label}</span>
              <input
                type="checkbox"
                checked={guardrails[rule.key]}
                onChange={(e) => setGuardrails({ ...guardrails, [rule.key]: e.target.checked })}
                className="accent-[#D93636]"
              />
            </label>
          ))}
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-[12px]">
          <div>
            <label className="block font-semibold text-[#737373] mb-1">Before (Raw Input Simulator)</label>
            <textarea
              rows={3}
              value={sampleText}
              onChange={(e) => setSampleText(e.target.value)}
              className="w-full border border-[#E0E0E0] rounded-md p-2.5 font-mono text-[12px]"
            />
          </div>
          <div>
            <label className="block font-semibold text-[#16803C] mb-1">After (Sent to LLM Provider & Trace Store)</label>
            <div className="w-full min-h-[76px] border border-[#BBF7D0] bg-[#ECFDF5]/40 rounded-md p-2.5 font-mono text-[12px] text-[#252525]">
              {redactedText}
            </div>
          </div>
        </div>
      </Card>

      {/* B. Blocked Topics & C. JSON Schema */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card className="p-4 space-y-3">
          <h2 className="text-[14px] font-semibold">B. Blocked Topics Policy (Per Team)</h2>
          <select
            value={selectedTeamId}
            onChange={(e) => setSelectedTeamId(e.target.value)}
            className="w-full text-[12px] border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white"
          >
            {teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </select>
          <div className="flex flex-wrap gap-1.5">
            {activeTeam.blockedTopics.map((topic) => (
              <span key={topic} className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[#FFF1F1] border border-[#FAD4D4] text-[#D93636] text-[12px]">
                {topic}
                <button
                  onClick={() => {
                    setTeams(teams.map((t) => t.id === activeTeam.id ? { ...t, blockedTopics: t.blockedTopics.filter((x) => x !== topic) } : t));
                    notify(`Removed blocked topic "${topic}".`);
                  }}
                >
                  <X className="w-3 h-3" />
                </button>
              </span>
            ))}
          </div>
          <div className="flex gap-2">
            <input
              value={newTopic}
              onChange={(e) => setNewTopic(e.target.value)}
              placeholder="Add blocked topic (e.g. crypto_advice)"
              className="flex-1 text-[12px] border border-[#E0E0E0] rounded-md px-2.5 py-1.5"
            />
            <Button
              variant="primary"
              size="sm"
              onClick={() => {
                if (!newTopic.trim()) return;
                setTeams(teams.map((t) => t.id === activeTeam.id ? { ...t, blockedTopics: [...t.blockedTopics, newTopic.trim()] } : t));
                setNewTopic('');
                notify('Blocked topic added to team policy.');
              }}
            >
              Add
            </Button>
          </div>
        </Card>

        <Card className="p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-[14px] font-semibold">C. JSON Schema Validation & Repair</h2>
            <Badge variant="info">Auto-Repair Retry: 1</Badge>
          </div>
          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            {['Model Response', 'Validate JSON Schema', 'Invalid? Auto-Repair Prompt', 'Re-Validate', 'Return'].map((s, i, arr) => (
              <React.Fragment key={s}>
                <span className="px-2 py-1 rounded bg-[#FAFAFA] border border-[#E8E8E8] font-medium">{s}</span>
                {i < arr.length - 1 && <ArrowRight className="w-3 h-3 text-[#D93636]" />}
              </React.Fragment>
            ))}
          </div>
          <pre className="text-[11px] font-mono bg-[#F7F7F7] border border-[#E8E8E8] rounded p-2.5 overflow-x-auto">
{`{
  "type": "object",
  "required": ["order_id", "refund_eligible", "reason"],
  "properties": {
    "order_id": { "type": "string" },
    "refund_eligible": { "type": "boolean" },
    "reason": { "type": "string" }
  }
}`}
          </pre>
        </Card>
      </div>
    </div>
  );
}

// ============================================================================
// SCREEN 09 — PROMPT REGISTRY
// ============================================================================

function PromptRegistryScreen({ prompts, setPrompts, notify, setConfirmDialog }) {
  const [selectedId, setSelectedId] = useState(prompts[0].id);
  const activePrompt = prompts.find((p) => p.id === selectedId) || prompts[0];
  const [selectedVer, setSelectedVer] = useState(activePrompt.prodVersion);
  const [compareMode, setCompareMode] = useState(false);

  const currentVerObj = activePrompt.versions.find((v) => v.version === selectedVer) || activePrompt.versions[activePrompt.versions.length - 1];
  const [draftSystem, setDraftSystem] = useState(currentVerObj.system);

  useEffect(() => {
    const v = activePrompt.versions.find((x) => x.version === selectedVer) || activePrompt.versions[activePrompt.versions.length - 1];
    setDraftSystem(v.system);
  }, [selectedId, selectedVer, activePrompt]);

  const handleSaveNewVersion = () => {
    const nextNum = activePrompt.versions.length + 1;
    const nextVer = `v${nextNum}`;
    const updated = prompts.map((p) =>
      p.id === activePrompt.id
        ? {
            ...p,
            updatedAt: 'Just now',
            versions: [
              ...p.versions,
              {
                version: nextVer,
                summary: 'Updated instructions via Prompt Registry',
                createdAt: new Date().toISOString().slice(0, 10),
                model: currentVerObj.model,
                temperature: currentVerObj.temperature,
                system: draftSystem,
                userTemplate: currentVerObj.userTemplate
              }
            ]
          }
        : p
    );
    setPrompts(updated);
    setSelectedVer(nextVer);
    notify(`Created ${activePrompt.name} ${nextVer}.`);
  };

  const handlePromote = (ver) => {
    setConfirmDialog({
      title: `Promote ${activePrompt.name} ${ver} to Production?`,
      message: 'All applications resolving this prompt through the gateway will immediately use this version without a code deploy.',
      confirmLabel: 'Promote Live',
      onConfirm: () => {
        setPrompts(prompts.map((p) => (p.id === activePrompt.id ? { ...p, prodVersion: ver, status: 'Production' } : p)));
        notify(`Promoted ${activePrompt.name} ${ver} to Production.`);
      }
    });
  };

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Prompt Registry"
        subtitle="Version, compare and promote production prompts without redeploying services."
        actions={
          <Button variant="secondary" size="sm" onClick={() => setCompareMode(!compareMode)}>
            <GitBranch className="w-3.5 h-3.5" /> {compareMode ? 'Back to Editor' : 'Compare Versions'}
          </Button>
        }
      />

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Prompt List */}
        <Card className="lg:col-span-3 p-3 space-y-1 h-fit">
          <div className="text-[11px] font-semibold text-[#737373] uppercase px-2 pb-1">Registered Prompts</div>
          {prompts.map((p) => (
            <button
              key={p.id}
              onClick={() => {
                setSelectedId(p.id);
                setSelectedVer(p.prodVersion);
              }}
              className={`w-full text-left px-2.5 py-2 rounded-md text-[12px] transition-colors ${
                p.id === activePrompt.id ? 'bg-[#FFF1F1] text-[#D93636]' : 'hover:bg-[#F7F7F7] text-[#252525]'
              }`}
            >
              <div className="flex items-center justify-between">
                <span className="font-mono font-semibold">{p.name}</span>
                <Badge variant={p.id === activePrompt.id ? 'brand' : 'neutral'}>{p.prodVersion}</Badge>
              </div>
              <div className="text-[11px] text-[#737373] truncate mt-0.5">{p.description}</div>
            </button>
          ))}
        </Card>

        {/* Editor / Diff View */}
        <Card className="lg:col-span-9 p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#F0F0F0] pb-3">
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-[15px] font-semibold font-mono">{activePrompt.name}</h2>
                <Badge variant="success">Prod: {activePrompt.prodVersion}</Badge>
              </div>
              <p className="text-[12px] text-[#737373] mt-0.5">{activePrompt.description} · Owner: {activePrompt.owner}</p>
            </div>
            <div className="flex items-center gap-2">
              <select
                value={selectedVer}
                onChange={(e) => setSelectedVer(e.target.value)}
                className="text-[12px] border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white"
              >
                {activePrompt.versions.map((v) => (
                  <option key={v.version} value={v.version}>
                    {v.version} — {v.summary} {v.version === activePrompt.prodVersion ? '(PROD)' : ''}
                  </option>
                ))}
              </select>
              {selectedVer !== activePrompt.prodVersion && (
                <Button variant="primary" size="sm" onClick={() => handlePromote(selectedVer)}>
                  Promote {selectedVer}
                </Button>
              )}
            </div>
          </div>

          {compareMode && activePrompt.versions.length >= 2 ? (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-[12px]">
              <div className="border border-[#FECACA] bg-[#FEF2F2]/40 rounded-md p-3">
                <div className="font-semibold text-[#DC2626] mb-1.5">
                  {activePrompt.versions[0].version} ({activePrompt.versions[0].summary})
                </div>
                <pre className="whitespace-pre-wrap font-mono text-[12px] text-[#252525]">
                  {activePrompt.versions[0].system}
                </pre>
              </div>
              <div className="border border-[#BBF7D0] bg-[#ECFDF5]/40 rounded-md p-3">
                <div className="font-semibold text-[#16803C] mb-1.5">
                  {activePrompt.versions[activePrompt.versions.length - 1].version} ({activePrompt.versions[activePrompt.versions.length - 1].summary})
                </div>
                <pre className="whitespace-pre-wrap font-mono text-[12px] text-[#252525]">
                  {activePrompt.versions[activePrompt.versions.length - 1].system}
                </pre>
              </div>
            </div>
          ) : (
            <div className="space-y-3 text-[12px]">
              <div>
                <label className="block font-semibold text-[#525252] mb-1">System Instructions</label>
                <textarea
                  rows={6}
                  value={draftSystem}
                  onChange={(e) => setDraftSystem(e.target.value)}
                  className="w-full border border-[#E0E0E0] rounded-md p-3 font-mono text-[12px] focus:border-[#D93636] focus:outline-none"
                />
              </div>
              <div>
                <label className="block font-semibold text-[#525252] mb-1">Template Variables</label>
                <div className="flex flex-wrap gap-1.5">
                  {activePrompt.variables.map((v) => (
                    <span key={v} className="font-mono text-[11px] bg-[#FFF1F1] text-[#D93636] border border-[#FAD4D4] px-2 py-0.5 rounded">
                      {v}
                    </span>
                  ))}
                </div>
              </div>
              <div className="flex items-center gap-2 pt-2">
                <Button variant="primary" size="sm" onClick={handleSaveNewVersion}>
                  Create New Version
                </Button>
                <Button variant="secondary" size="sm" onClick={() => notify('Draft saved locally.')}>
                  Save Draft
                </Button>
              </div>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}

// ============================================================================
// SCREEN 10 — EVALUATION CENTRE
// ============================================================================

function EvaluationScreen({ prompts, setPrompts, notify, setConfirmDialog }) {
  const [running, setRunning] = useState(false);
  const [results, setResults] = useState([
    { config: 'Prompt v1 + OpenAI (gpt-4o-mini)', accuracy: 82, latency: 810, cost: 0.09 },
    { config: 'Prompt v1 + Gemini (2.0-flash)', accuracy: 80, latency: 690, cost: 0.05 },
    { config: 'Prompt v2 + OpenAI (gpt-4o-mini)', accuracy: 91, latency: 760, cost: 0.08 },
    { config: 'Prompt v2 + Gemini (2.0-flash)', accuracy: 89, latency: 640, cost: 0.04 }
  ]);

  const startMockEval = () => {
    setRunning(true);
    setTimeout(() => {
      setRunning(false);
      notify('Simulated 4-way evaluation run completed (25 test cases).');
    }, 900);
  };

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Evaluation Centre"
        subtitle="Compare prompt v1 vs v2 across 2 models on accuracy, latency and INR cost before promotion."
        actions={
          <Badge variant="warning">Simulated Eval Results (Demo)</Badge>
        }
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
        <KpiCard label="Total Eval Runs" value="48" />
        <KpiCard label="Best Accuracy" value="91.0%" trend="+9.0%" trendPositive />
        <KpiCard label="Avg Eval Latency" value="725 ms" />
        <KpiCard label="Avg Cost / Case" value="₹0.065" />
      </div>

      {/* Run Configuration Bar */}
      <Card className="p-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 items-end text-[12px]">
          <div>
            <label className="block font-medium text-[#737373] mb-1">1. Prompt</label>
            <select className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white">
              {prompts.map((p) => <option key={p.id}>{p.name}</option>)}
            </select>
          </div>
          <div>
            <label className="block font-medium text-[#737373] mb-1">2. Versions</label>
            <input readOnly value="v1 vs v2" className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-[#FAFAFA]" />
          </div>
          <div>
            <label className="block font-medium text-[#737373] mb-1">3. Models</label>
            <input readOnly value="gpt-4o-mini vs gemini-2.0-flash" className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-[#FAFAFA]" />
          </div>
          <div>
            <label className="block font-medium text-[#737373] mb-1">4. Dataset</label>
            <select className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white">
              <option>refund_golden_set_v2 (25 cases)</option>
              <option>edge_case_pii_refunds (15 cases)</option>
            </select>
          </div>
          <Button variant="primary" size="sm" onClick={startMockEval} disabled={running} className="w-full">
            <Play className="w-3.5 h-3.5" /> {running ? 'Running Eval...' : 'Start Evaluation'}
          </Button>
        </div>
      </Card>

      {/* Results Table + Chart */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <Card className="lg:col-span-7 overflow-hidden">
          <div className="px-4 py-3 border-b border-[#E8E8E8] flex items-center justify-between">
            <h3 className="text-[14px] font-semibold">Comparison Matrix (2 Prompts × 2 Models)</h3>
            <Button
              variant="primary"
              size="sm"
              onClick={() =>
                setConfirmDialog({
                  title: 'Promote Winning Version (v2)?',
                  message: 'Prompt v2 achieved 91% accuracy (+9% over v1) with lower latency. Promote to production?',
                  confirmLabel: 'Promote Winner',
                  onConfirm: () => {
                    setPrompts(prompts.map((p) => (p.id === 'pr_refund' ? { ...p, prodVersion: 'v2' } : p)));
                    notify('Promoted winning prompt version to Production.');
                  }
                })
              }
            >
              Promote Winning Version
            </Button>
          </div>
          <table className="w-full text-left border-collapse text-[13px]">
            <thead>
              <tr className="border-b border-[#E8E8E8] bg-[#FAFAFA] text-[11px] font-semibold text-[#737373] uppercase">
                <th className="py-2.5 px-4">Configuration</th>
                <th className="py-2.5 px-4">Accuracy</th>
                <th className="py-2.5 px-4">Avg Latency</th>
                <th className="py-2.5 px-4">Avg Cost</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#F0F0F0]">
              {results.map((r, i) => (
                <tr key={i} className={i === 2 ? 'bg-[#FFF1F1]/40' : ''}>
                  <td className="py-2.5 px-4 font-medium">
                    {r.config} {i === 2 && <Badge variant="brand">Recommended</Badge>}
                  </td>
                  <td className="py-2.5 px-4 font-semibold text-[#16803C]">{r.accuracy}%</td>
                  <td className="py-2.5 px-4">{r.latency} ms</td>
                  <td className="py-2.5 px-4">₹{r.cost.toFixed(2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>

        <Card className="lg:col-span-5 p-4">
          <h3 className="text-[14px] font-semibold mb-3">Accuracy Comparison (%)</h3>
          <div className="h-52">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={results} layout="vertical" margin={{ top: 0, right: 15, left: 10, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#F0F0F0" />
                <XAxis type="number" domain={[0, 100]} tick={{ fontSize: 11 }} />
                <YAxis type="category" dataKey="config" width={130} tick={{ fontSize: 10 }} />
                <Tooltip contentStyle={{ fontSize: 12 }} />
                <Bar dataKey="accuracy" fill="#D93636" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>
    </div>
  );
}

// ============================================================================
// SCREEN 11 — REQUEST TRACES & OBSERVABILITY
// ============================================================================

function TracesScreen({ traces, selectedTraceId, setSelectedTraceId }) {
  const [providerFilter, setProviderFilter] = useState('ALL');
  const filtered = providerFilter === 'ALL' ? traces : traces.filter((t) => t.provider === providerFilter);
  const activeTrace = traces.find((t) => t.id === selectedTraceId) || filtered[0];

  const timelineSteps = activeTrace
    ? [
        { step: '1. Request received', detail: 'POST /v1/chat/completions', ms: '+1 ms' },
        { step: '2. API key authenticated', detail: `Team: ${activeTrace.team}`, ms: '+3 ms' },
        { step: '3. Team policy & budget checked', detail: `Requested model: ${activeTrace.requestedModel}`, ms: '+5 ms' },
        { step: '4. Guardrails executed', detail: activeTrace.piiRedacted ? `Redacted: ${activeTrace.redactedTypes.join(', ')}` : 'Clean (no PII / blocked topics)', ms: '+9 ms' },
        { step: '5. Semantic cache checked', detail: `Result: ${activeTrace.cache}`, ms: '+14 ms' },
        { step: '6. Routing policy evaluated', detail: `Selected provider: ${activeTrace.provider}`, ms: '+16 ms' },
        { step: '7. Provider called', detail: `Model: ${activeTrace.model}`, ms: `+${Math.max(1, activeTrace.latencyMs - activeTrace.gatewayOverheadMs)} ms` },
        { step: '8. Fallback status', detail: activeTrace.fallback ? activeTrace.fallbackReason : 'Primary succeeded (no fallback)', ms: '—' },
        { step: '9. Response streamed to client', detail: `Status: ${activeTrace.status}`, ms: `${activeTrace.latencyMs} ms` },
        { step: '10. Trace queued asynchronously', detail: 'Published to Redis Streams → Trace Worker (non-blocking)', ms: 'Async' }
      ]
    : [];

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Request Traces"
        subtitle="Inspect every AI request lifecycle. Traces are persisted asynchronously and never contain raw customer PII."
        actions={
          <select
            value={providerFilter}
            onChange={(e) => setProviderFilter(e.target.value)}
            className="text-[12px] border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white"
          >
            <option value="ALL">All Providers</option>
            <option value="openai">OpenAI</option>
            <option value="gemini">Google Gemini</option>
          </select>
        }
      />

      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3.5">
        <KpiCard label="Total Requests" value="2.48M" />
        <KpiCard label="Success Rate" value="99.58%" />
        <KpiCard label="Error Rate" value="0.42%" />
        <KpiCard label="P50 Latency" value="680 ms" />
        <KpiCard label="P95 Latency" value="1,410 ms" subtext="GW Overhead p95: 24 ms" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Trace Table */}
        <Card className="lg:col-span-7 overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-[12px]">
              <thead>
                <tr className="border-b border-[#E8E8E8] bg-[#FAFAFA] text-[11px] font-semibold text-[#737373] uppercase">
                  <th className="py-2.5 px-3">ID</th>
                  <th className="py-2.5 px-3">Team</th>
                  <th className="py-2.5 px-3">Provider / Model</th>
                  <th className="py-2.5 px-3">Cost</th>
                  <th className="py-2.5 px-3">Latency</th>
                  <th className="py-2.5 px-3">Cache</th>
                  <th className="py-2.5 px-3">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F0F0F0]">
                {filtered.map((tr) => (
                  <tr
                    key={tr.id}
                    onClick={() => setSelectedTraceId(tr.id)}
                    className={`cursor-pointer ${activeTrace?.id === tr.id ? 'bg-[#FFF1F1]' : 'hover:bg-[#FAFAFA]'}`}
                  >
                    <td className="py-2.5 px-3 font-mono font-medium text-[#D93636]">{tr.id}</td>
                    <td className="py-2.5 px-3 font-medium">{tr.team}</td>
                    <td className="py-2.5 px-3">
                      <span className="capitalize">{tr.provider}</span> · <span className="font-mono text-[#737373]">{tr.model}</span>
                    </td>
                    <td className="py-2.5 px-3">₹{tr.costInr.toFixed(2)}</td>
                    <td className="py-2.5 px-3">{tr.latencyMs} ms</td>
                    <td className="py-2.5 px-3">
                      <Badge variant={tr.cache === 'HIT' ? 'success' : 'neutral'}>{tr.cache}</Badge>
                    </td>
                    <td className="py-2.5 px-3">
                      <Badge variant={tr.status.startsWith('200') ? 'success' : 'error'}>{tr.status}</Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        {/* Trace Inspector */}
        <Card className="lg:col-span-5 p-4 space-y-3">
          {activeTrace ? (
            <>
              <div className="flex items-center justify-between border-b border-[#F0F0F0] pb-2">
                <div>
                  <h3 className="text-[14px] font-semibold font-mono">{activeTrace.id}</h3>
                  <div className="text-[11px] text-[#737373]">{activeTrace.timestamp}</div>
                </div>
                <Badge variant={activeTrace.fallback ? 'warning' : 'success'}>
                  {activeTrace.fallback ? 'Fallback Used' : activeTrace.status}
                </Badge>
              </div>

              <div className="p-2.5 bg-[#FAFAFA] border border-[#E8E8E8] rounded text-[12px] space-y-1">
                <div className="text-[10px] font-semibold text-[#737373] uppercase">Redacted Prompt Log (PII Safe)</div>
                <div className="text-[#252525]">{activeTrace.promptSnippet}</div>
              </div>

              <div className="space-y-1.5">
                <div className="text-[11px] font-semibold text-[#737373] uppercase">Execution Timeline (10 Stages)</div>
                {timelineSteps.map((s) => (
                  <div key={s.step} className="flex items-start justify-between text-[11px] py-1 border-b border-[#F5F5F5] last:border-0">
                    <div>
                      <div className="font-medium text-[#252525]">{s.step}</div>
                      <div className="text-[#737373]">{s.detail}</div>
                    </div>
                    <span className="font-mono text-[#525252] shrink-0">{s.ms}</span>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <div className="text-[13px] text-[#737373]">Select a trace to inspect.</div>
          )}
        </Card>
      </div>
    </div>
  );
}

// ============================================================================
// SCREEN 12 — REFUND RESOLUTION AI AGENT (Reference App via Gateway)
// ============================================================================

function RefundAgentScreen({ prompts, onTraceCreated, onInspectTrace }) {
  const refundPrompt = prompts.find((p) => p.id === 'pr_refund') || prompts[0];
  const [input, setInput] = useState('');
  const [chat, setChat] = useState([
    { role: 'user', content: 'Hi, I ordered a product last week. Can you check my refund?' },
    { role: 'assistant', content: 'Sure! Could you please provide your order ID (e.g., ORD-1001, ORD-1002, or ORD-1003)?' },
    { role: 'user', content: 'ORD-1001' },
    {
      role: 'tool',
      toolName: 'get_order_details',
      args: { order_id: 'ORD-1001' },
      result: MOCK_ORDERS_DB['ORD-1001']
    },
    {
      role: 'assistant',
      content: 'Your refund for order ORD-1001 (Noise-Cancelling Wireless Headphones, ₹4,999) is currently being processed. Please allow 3–5 business days for the credit to appear.'
    }
  ]);
  const [lastStats, setLastStats] = useState({
    traceId: 'tr_9081a',
    provider: 'openai (gpt-4o-mini)',
    tokens: 540,
    latency: 742,
    toolCalls: 1,
    cost: 0.06
  });

  const sendMessage = (e) => {
    e.preventDefault();
    if (!input.trim()) return;
    const userText = input.trim();
    setInput('');

    const match = userText.toUpperCase().match(/ORD-\d{4}/);
    const orderId = match ? match[0] : null;
    const nextChat = [...chat, { role: 'user', content: userText }];
    let toolCount = 0;
    let reply = '';

    if (orderId && MOCK_ORDERS_DB[orderId]) {
      const order = MOCK_ORDERS_DB[orderId];
      toolCount = 1;
      nextChat.push({
        role: 'tool',
        toolName: userText.toLowerCase().includes('initiate') ? 'initiate_refund_request' : 'get_order_details',
        args: { order_id: orderId },
        result: order
      });
      if (order.eligible_for_new_refund) {
        reply = `Order ${orderId} (${order.item}, ₹${order.amount_inr}) is delivered and eligible for a refund. I have logged a simulated refund request against the mock orders database (no real financial transaction is executed).`;
      } else {
        reply = `Order ${orderId} (${order.item}) currently has refund status: ${order.refund_status}. Expected timeline: ${order.eta_days}.`;
      }
    } else {
      reply = 'Please include a valid mock Order ID such as ORD-1001, ORD-1002, or ORD-1003 so I can query the orders database through the gateway.';
    }

    nextChat.push({ role: 'assistant', content: reply });
    setChat(nextChat);

    const traceId = `tr_ag_${Math.random().toString(36).slice(2, 6)}`;
    setLastStats({
      traceId,
      provider: 'gemini (gemini-2.0-flash)',
      tokens: 468,
      latency: 695,
      toolCalls: toolCount,
      cost: 0.04
    });

    onTraceCreated({
      id: traceId,
      timestamp: new Date().toISOString().replace('T', ' ').slice(0, 19),
      team: 'Customer Support',
      model: 'gemini-2.0-flash',
      requestedModel: 'auto',
      provider: 'gemini',
      inputTokens: 310,
      outputTokens: 158,
      costInr: 0.04,
      latencyMs: 695,
      gatewayOverheadMs: 16,
      cache: 'MISS',
      fallback: false,
      fallbackReason: null,
      status: '200 OK',
      piiRedacted: false,
      redactedTypes: [],
      promptSnippet: `[Refund Agent] ${userText}`,
      responseSnippet: reply
    });
  };

  return (
    <div className="space-y-4">
      <SectionHeader
        title="Refund Resolution Agent"
        subtitle="Reference AI agent communicating exclusively through POST /v1/chat/completions on the Tomato AI Gateway."
        actions={<Badge variant="warning">Mock Orders DB Only · No Real Transactions</Badge>}
      />

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* LEFT: Agent Config */}
        <Card className="lg:col-span-3 p-4 space-y-3 text-[12px] h-fit">
          <h3 className="text-[13px] font-semibold border-b border-[#F0F0F0] pb-2">Agent Configuration</h3>
          <div>
            <div className="text-[#737373]">Agent Name</div>
            <div className="font-semibold">Tomato Refund Resolver</div>
          </div>
          <div>
            <div className="text-[#737373]">Gateway Endpoint</div>
            <div className="font-mono text-[11px] bg-[#F7F7F7] px-2 py-1 rounded mt-0.5">POST /v1/chat/completions</div>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <div className="text-[#737373]">Model</div>
              <div className="font-mono font-semibold">auto</div>
            </div>
            <div>
              <div className="text-[#737373]">Prompt Ver</div>
              <div className="font-mono font-semibold text-[#D93636]">{refundPrompt.prodVersion}</div>
            </div>
          </div>
          <div>
            <div className="text-[#737373] mb-1.5">Enabled Tools (Mock DB)</div>
            <div className="space-y-1.5">
              {['get_order_details', 'check_refund_status', 'initiate_refund_request'].map((tool) => (
                <div key={tool} className="flex items-center gap-1.5 px-2 py-1 rounded bg-[#FAFAFA] border border-[#E8E8E8] font-mono text-[11px]">
                  <CheckCircle2 className="w-3 h-3 text-[#16803C]" /> {tool}
                </div>
              ))}
            </div>
          </div>
          <div className="pt-2 border-t border-[#F0F0F0] text-[11px] text-[#737373]">
            Try asking about <span className="font-mono font-semibold text-[#252525]">ORD-1002</span> or <span className="font-mono font-semibold text-[#252525]">ORD-1003</span>.
          </div>
        </Card>

        {/* CENTRE: Conversation */}
        <Card className="lg:col-span-6 p-4 flex flex-col h-[520px]">
          <div className="text-[13px] font-semibold border-b border-[#F0F0F0] pb-2 mb-3">
            Customer Conversation
          </div>
          <div className="flex-1 overflow-y-auto space-y-3 pr-1">
            {chat.map((msg, i) => {
              if (msg.role === 'tool') {
                return (
                  <div key={i} className="p-2.5 rounded-md bg-[#FAFAFA] border border-[#E8E8E8] text-[11px] font-mono">
                    <div className="flex items-center justify-between mb-1">
                      <span className="font-semibold text-[#D93636]">Tool Call: {msg.toolName}</span>
                      <Badge variant="success">Executed (Mock DB)</Badge>
                    </div>
                    <div className="text-[#737373]">Args: {JSON.stringify(msg.args)}</div>
                    <div className="mt-1 text-[#252525] bg-white p-1.5 rounded border border-[#EFEFEF]">
                      Order: {msg.result.order_id} · Status: {msg.result.order_status} · Refund: {msg.result.refund_status}
                    </div>
                  </div>
                );
              }
              const isUser = msg.role === 'user';
              return (
                <div key={i} className={`flex ${isUser ? 'justify-end' : 'justify-start'}`}>
                  <div
                    className={`max-w-[85%] px-3 py-2 rounded-lg text-[13px] ${
                      isUser
                        ? 'bg-[#D93636] text-white'
                        : 'bg-[#F7F7F7] border border-[#E8E8E8] text-[#252525]'
                    }`}
                  >
                    {msg.content}
                  </div>
                </div>
              );
            })}
          </div>
          <form onSubmit={sendMessage} className="mt-3 pt-3 border-t border-[#F0F0F0] flex gap-2">
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask about ORD-1002 or ORD-1003..."
              className="flex-1 text-[13px] border border-[#E0E0E0] rounded-md px-3 py-2 focus:border-[#D93636] focus:outline-none"
            />
            <Button variant="primary" size="md" type="submit">
              <Send className="w-3.5 h-3.5" /> Send
            </Button>
          </form>
        </Card>

        {/* RIGHT: Live Observability */}
        <Card className="lg:col-span-3 p-4 space-y-3 text-[12px] h-fit">
          <div className="flex items-center justify-between border-b border-[#F0F0F0] pb-2">
            <h3 className="text-[13px] font-semibold">Live Observability</h3>
            <Badge variant="success">Via Gateway</Badge>
          </div>
          <div className="space-y-2">
            <div className="flex justify-between"><span className="text-[#737373]">Last Trace ID</span><span className="font-mono font-medium">{lastStats.traceId}</span></div>
            <div className="flex justify-between"><span className="text-[#737373]">Provider</span><span className="font-medium">{lastStats.provider}</span></div>
            <div className="flex justify-between"><span className="text-[#737373]">Tokens Used</span><span className="font-medium">{lastStats.tokens}</span></div>
            <div className="flex justify-between"><span className="text-[#737373]">Latency</span><span className="font-medium">{lastStats.latency} ms</span></div>
            <div className="flex justify-between"><span className="text-[#737373]">Tool Calls</span><span className="font-medium">{lastStats.toolCalls}</span></div>
            <div className="flex justify-between"><span className="text-[#737373]">Cost (INR)</span><span className="font-medium">₹{lastStats.cost.toFixed(2)}</span></div>
          </div>
          <Button variant="secondary" size="sm" className="w-full" onClick={() => onInspectTrace(lastStats.traceId)}>
            View Complete Trace →
          </Button>
        </Card>
      </div>
    </div>
  );
}

// ============================================================================
// SCREEN 13 — SYSTEM HEALTH
// ============================================================================

function SystemHealthScreen() {
  const services = [
    { name: 'Gateway API (FastAPI)', status: 'Operational', uptime: '99.99%', latency: '18 ms', meta: 'Active streams: 42' },
    { name: 'PostgreSQL (Control Plane)', status: 'Operational', uptime: '99.98%', latency: '4 ms', meta: 'Pool: 18/50 conns' },
    { name: 'Redis (Limits, Cache, Streams)', status: 'Operational', uptime: '99.99%', latency: '1.2 ms', meta: 'Queue depth: 14' },
    { name: 'Trace Worker (Async)', status: 'Operational', uptime: '99.95%', latency: '45 ms', meta: 'Lag: 0.2s' },
    { name: 'Evaluation Worker', status: 'Operational', uptime: '99.90%', latency: '—', meta: 'Idle · 0 queued' },
    { name: 'OpenAI Upstream Adapter', status: 'Operational', uptime: '99.92%', latency: '780 ms', meta: 'CB: CLOSED' },
    { name: 'Google Gemini Adapter', status: 'Operational', uptime: '99.98%', latency: '690 ms', meta: 'CB: CLOSED' }
  ];

  return (
    <div className="space-y-5">
      <SectionHeader
        title="System Health"
        subtitle="Monitor availability, queue depth, and latency of every platform service."
        actions={<Badge variant="success">All Systems Operational (Demo)</Badge>}
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
        {services.map((s) => (
          <Card key={s.name} className="p-4 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-[13px] font-semibold">{s.name}</span>
              <Badge variant="success">{s.status}</Badge>
            </div>
            <div className="grid grid-cols-2 gap-2 text-[12px] pt-1">
              <div><span className="text-[#737373]">Uptime:</span> <span className="font-medium">{s.uptime}</span></div>
              <div><span className="text-[#737373]">Latency:</span> <span className="font-medium">{s.latency}</span></div>
            </div>
            <div className="text-[11px] text-[#737373] pt-1 border-t border-[#F0F0F0]">{s.meta}</div>
          </Card>
        ))}
      </div>
    </div>
  );
}

// ============================================================================
// SCREEN 14 — AUDIT LOGS & SETTINGS
// ============================================================================

function AuditLogsScreen() {
  return (
    <div className="space-y-5">
      <SectionHeader title="Audit Logs" subtitle="Immutable record of administrative actions, key events, and automated policy triggers." />
      <Card className="overflow-hidden">
        <table className="w-full text-left border-collapse text-[12px]">
          <thead>
            <tr className="border-b border-[#E8E8E8] bg-[#FAFAFA] text-[11px] font-semibold text-[#737373] uppercase">
              <th className="py-2.5 px-4">Timestamp</th>
              <th className="py-2.5 px-4">Actor</th>
              <th className="py-2.5 px-4">Action</th>
              <th className="py-2.5 px-4">Target</th>
              <th className="py-2.5 px-4">Source</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#F0F0F0]">
            {AUDIT_LOGS_DATA.map((log) => (
              <tr key={log.id} className="hover:bg-[#FAFAFA]">
                <td className="py-2.5 px-4 text-[#737373]">{log.time}</td>
                <td className="py-2.5 px-4 font-medium">{log.actor}</td>
                <td className="py-2.5 px-4">{log.action}</td>
                <td className="py-2.5 px-4"><Badge variant="neutral">{log.target}</Badge></td>
                <td className="py-2.5 px-4 font-mono text-[#737373]">{log.ip}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}

function SettingsScreen({ notify }) {
  return (
    <div className="space-y-5 max-w-4xl">
      <SectionHeader title="Settings" subtitle="Workspace configuration, masked provider credentials, and test-hook flags." />
      <Card className="p-4 space-y-4 text-[13px]">
        <h3 className="text-[14px] font-semibold border-b border-[#F0F0F0] pb-2">Provider Credentials (Masked)</h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="block text-[11px] text-[#737373] mb-1">OPENAI_API_KEY</label>
            <input readOnly value="sk-proj-••••••••••••••••••••4x9A" className="w-full font-mono text-[12px] bg-[#F7F7F7] border border-[#E8E8E8] rounded px-3 py-1.5" />
          </div>
          <div>
            <label className="block text-[11px] text-[#737373] mb-1">GEMINI_API_KEY</label>
            <input readOnly value="AIzaSy••••••••••••••••••••8k2Q" className="w-full font-mono text-[12px] bg-[#F7F7F7] border border-[#E8E8E8] rounded px-3 py-1.5" />
          </div>
        </div>
        <h3 className="text-[14px] font-semibold border-b border-[#F0F0F0] pb-2 pt-2">Evaluation & Chaos Hooks</h3>
        <label className="flex items-center justify-between text-[12px]">
          <span>ENABLE_EVAL_TEST_HOOKS (Enables /api/eval/team & /api/eval/providers)</span>
          <input type="checkbox" defaultChecked className="accent-[#D93636]" />
        </label>
        <Button variant="primary" size="sm" onClick={() => notify('Settings saved (demo state).')}>
          Save Settings
        </Button>
      </Card>
    </div>
  );
}

// ============================================================================
// SCREEN 15 — SYSTEM ARCHITECTURE BLUEPRINT
// ============================================================================

function ArchitectureScreen({ navigate }) {
  return (
    <div className="space-y-5">
      <SectionHeader
        title="System Architecture"
        subtitle="Multi-service blueprint separating the synchronous hot path from asynchronous tracing and evaluations."
        actions={
          <Button variant="secondary" size="sm" onClick={() => navigate('api-docs')}>
            View API Contracts →
          </Button>
        }
      />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Hot Path */}
        <Card className="p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-[14px] font-semibold text-[#D93636]">1. Synchronous Data Plane (Hot Path &lt; 50ms GW)</h3>
            <Badge variant="brand">FastAPI Gateway</Badge>
          </div>
          <div className="space-y-2 text-[12px]">
            {[
              'Client Apps & Refund Agent → POST /v1/chat/completions',
              'Auth & Team Identification (Bearer API Key via Redis/PG cache)',
              'Rate Limit (Redis RPM) + Budget Check (INR / Tokens)',
              'Guardrails: PII Redaction (Phone/Email/Aadhaar/PAN) & Blocked Topics',
              'Semantic Cache Lookup (pgvector / Redis, isolated by team_id)',
              'Routing Policy (CHEAPEST/FASTEST/BEST_QUALITY) + Circuit Breaker',
              'Provider Adapters (OpenAI / Gemini) with SSE Streaming & Tool Calls',
              'JSON Schema Validation + 1 Automatic Repair Retry'
            ].map((step, i) => (
              <div key={i} className="p-2 rounded bg-[#FAFAFA] border border-[#E8E8E8] flex items-center gap-2">
                <span className="w-5 h-5 rounded-full bg-[#FFF1F1] text-[#D93636] text-[11px] font-bold flex items-center justify-center shrink-0">
                  {i + 1}
                </span>
                <span>{step}</span>
              </div>
            ))}
          </div>
        </Card>

        {/* Async & Control Plane */}
        <div className="space-y-4">
          <Card className="p-4 space-y-2.5">
            <div className="flex items-center justify-between">
              <h3 className="text-[14px] font-semibold">2. Async Trace Pipeline (Non-Blocking)</h3>
              <Badge variant="info">Redis Streams → Worker</Badge>
            </div>
            <p className="text-[12px] text-[#737373]">
              Hot path ends as soon as the final SSE chunk is flushed. Trace payloads (already PII-redacted) are pushed to Redis Streams and persisted asynchronously by the Trace Worker into PostgreSQL/ClickHouse.
            </p>
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              {['Gateway', 'XADD Redis Stream', 'Trace Worker', 'Trace Store', 'Observability UI'].map((s, i, arr) => (
                <React.Fragment key={s}>
                  <span className="px-2 py-1 rounded bg-[#EFF6FF] border border-[#BFDBFE] text-[#1E40AF] font-medium">{s}</span>
                  {i < arr.length - 1 && <ArrowRight className="w-3 h-3 text-[#2563EB]" />}
                </React.Fragment>
              ))}
            </div>
          </Card>

          <Card className="p-4 space-y-2.5">
            <h3 className="text-[14px] font-semibold">3. Control Plane & Eval Runner</h3>
            <ul className="list-disc pl-4 text-[12px] text-[#525252] space-y-1">
              <li><strong>PostgreSQL:</strong> Teams, hashed API keys, INR/token budgets, routing policies, versioned prompts, eval runs.</li>
              <li><strong>Redis:</strong> Sliding-window RPM rate limits, circuit-breaker counters, semantic cache, Redis Streams.</li>
              <li><strong>Eval Runner:</strong> Background jobs comparing Prompt v1 vs v2 across 2 models on accuracy, latency, and ₹ cost.</li>
              <li><strong>Reference App:</strong> Refund Resolution Agent calling only the Gateway API with mock order DB tools.</li>
            </ul>
          </Card>
        </div>
      </div>
    </div>
  );
}

// ============================================================================
// SCREEN 16 — REQUIRED API CONTRACTS & TEST HOOKS
// ============================================================================

function ApiContractsScreen({ notify }) {
  const copy = (txt) => {
    navigator.clipboard?.writeText(txt);
    notify('Contract snippet copied.');
  };

  const contracts = [
    {
      title: '1. Main OpenAI-Compatible Gateway',
      endpoint: 'POST /v1/chat/completions',
      desc: 'Supports stream: true (SSE), tools, Authorization: Bearer <API_KEY>, and model: "auto" (routes via team policy).',
      snippet: `curl -X POST https://your-app.vercel.app/v1/chat/completions \\
  -H "Authorization: Bearer tomato_live_xxxxxxxxx" \\
  -H "Content-Type: application/json" \\
  -H "X-Tomato-Chaos: fail-provider=openai" \\
  -d '{"model":"auto","stream":true,"messages":[{"role":"user","content":"Where is my refund?"}]}'`
    },
    {
      title: '2. Automated Test Hook — Create Team',
      endpoint: 'POST /api/eval/team',
      desc: 'Enabled via ENABLE_EVAL_TEST_HOOKS=true. Accepts optional rpm, budget_inr, blocked_topics and returns {"api_key"}.',
      snippet: `// Request
{ "rpm": 60, "budget_inr": 500, "blocked_topics": ["gambling"] }

// Response
{ "api_key": "tomato_live_xxxxxxxxx" }`
    },
    {
      title: '3. Automated Test Hook — List Providers',
      endpoint: 'GET /api/eval/providers',
      desc: 'Returns exact provider names accepted by the X-Tomato-Chaos: fail-provider=<name> header.',
      snippet: `// Response
{ "providers": ["openai", "gemini"] }`
    }
  ];

  return (
    <div className="space-y-5 max-w-4xl">
      <SectionHeader
        title="API Contracts & Automated Eval Hooks"
        subtitle="Exact endpoint paths, headers, and JSON fields required for Round 2 automated verification."
      />
      {contracts.map((c) => (
        <Card key={c.title} className="p-4 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-[14px] font-semibold">{c.title}</h3>
            <Badge variant="brand">{c.endpoint}</Badge>
          </div>
          <p className="text-[12px] text-[#737373]">{c.desc}</p>
          <div className="relative">
            <pre className="text-[11px] font-mono bg-[#F7F7F7] border border-[#E8E8E8] rounded p-3 overflow-x-auto">
              {c.snippet}
            </pre>
            <button
              onClick={() => copy(c.snippet)}
              className="absolute top-2 right-2 p-1.5 bg-white border border-[#E0E0E0] rounded text-[#525252] hover:text-[#D93636]"
            >
              <Copy className="w-3.5 h-3.5" />
            </button>
          </div>
        </Card>
      ))}
    </div>
  );
}

// ============================================================================
// SCREEN 17 — BONUS LABS (MCP Server, Shadow Traffic, A/B Routing)
// ============================================================================

function BonusLabsScreen({ notify }) {
  const [tab, setTab] = useState('mcp');
  const [mcpResult, setMcpResult] = useState(null);

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Bonus Capabilities (Optional +30 pts)"
        subtitle="Separated from mandatory M1–M8 features: MCP Server, Shadow Traffic, and A/B Routing."
      />

      <div className="flex border-b border-[#E8E8E8] gap-5 text-[13px]">
        {[
          { id: 'mcp', label: 'MCP Server Tools' },
          { id: 'shadow', label: 'Shadow Traffic (G3)' },
          { id: 'ab', label: 'A/B Routing Experiments' }
        ].map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            className={`pb-2.5 font-medium border-b-2 ${
              tab === t.id ? 'border-[#D93636] text-[#D93636]' : 'border-transparent text-[#737373]'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === 'mcp' && (
        <Card className="p-4 space-y-3 max-w-2xl">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-[14px] font-semibold font-mono">which_team_spent_the_most_yesterday</h3>
              <p className="text-[12px] text-[#737373]">MCP tool querying platform usage analytics over Tomato AI.</p>
            </div>
            <Button
              variant="primary"
              size="sm"
              onClick={() => {
                setMcpResult({
                  tool: 'which_team_spent_the_most_yesterday',
                  top_team: 'Customer Support',
                  spend_inr: 1940.5,
                  requests: 71200,
                  primary_provider: 'openai'
                });
                notify('MCP tool executed (simulated).');
              }}
            >
              <Play className="w-3.5 h-3.5" /> Test Tool
            </Button>
          </div>
          {mcpResult && (
            <pre className="text-[12px] font-mono bg-[#F7F7F7] border border-[#E8E8E8] rounded p-3">
              {JSON.stringify(mcpResult, null, 2)}
            </pre>
          )}
        </Card>
      )}

      {tab === 'shadow' && (
        <Card className="p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-[14px] font-semibold">Shadow Traffic Mirroring (10% Async)</h3>
            <Badge variant="info">Non-Blocking · Customer Never Sees Candidate</Badge>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-[12px]">
            <div className="p-3 border border-[#E8E8E8] rounded bg-[#FAFAFA]">
              <div className="font-semibold">Production: gpt-4o-mini</div>
              <div className="text-[#737373] mt-1">Avg Latency: 760 ms · Avg Cost: ₹0.08/req</div>
            </div>
            <div className="p-3 border border-[#FAD4D4] rounded bg-[#FFF1F1]/40">
              <div className="font-semibold text-[#D93636]">Candidate (Shadow): gemini-2.0-flash</div>
              <div className="text-[#737373] mt-1">Avg Latency: 640 ms (-15.8%) · Avg Cost: ₹0.04/req (-50%)</div>
            </div>
          </div>
        </Card>
      )}

      {tab === 'ab' && (
        <Card className="p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-[14px] font-semibold">Experiment: Refund Triage 50/50 Split</h3>
            <Badge variant="success">Running</Badge>
          </div>
          <div className="text-[12px] text-[#525252]">
            Variant A (50%): <strong>gpt-4o-mini</strong> · 90.4% resolution · 780ms · ₹0.08<br />
            Variant B (50%): <strong>gemini-2.0-flash</strong> · 89.8% resolution · 650ms · ₹0.04
          </div>
        </Card>
      )}
    </div>
  );
}