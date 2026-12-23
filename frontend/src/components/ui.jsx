import React from 'react';
import { AlertCircle, RefreshCw, Inbox } from 'lucide-react';

export const COLORS = {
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

export const TomatoLogo = () => (
  <svg width="28" height="28" viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg" aria-label="Tomato AI Logo">
    <rect width="32" height="32" rx="8" fill="#D93636" />
    <circle cx="16" cy="17.5" r="7.5" fill="#FFFFFF" />
    <path d="M16 7.5C16 7.5 17.8 9.2 19.8 9.2C18.5 10.6 17.2 11 16 11C14.8 11 13.5 10.6 12.2 9.2C14.2 9.2 16 7.5 16 7.5Z" fill="#FFFFFF" />
    <circle cx="16" cy="17.5" r="3" fill="#D93636" />
  </svg>
);

export const Badge = ({ children, variant = 'neutral' }) => {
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

export const Card = ({ children, className = '' }) => (
  <div className={`bg-white border border-[#E8E8E8] rounded-lg shadow-[0_1px_2px_rgba(0,0,0,0.02)] ${className}`}>
    {children}
  </div>
);

export const SectionHeader = ({ title, subtitle, actions }) => (
  <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 mb-5">
    <div>
      <h1 className="text-xl font-semibold text-[#252525] tracking-tight">{title}</h1>
      {subtitle && <p className="text-[13px] text-[#737373] mt-0.5">{subtitle}</p>}
    </div>
    {actions && <div className="flex items-center gap-2 flex-wrap">{actions}</div>}
  </div>
);

export const KpiCard = ({ label, value, trend, trendPositive, subtext, onClick }) => (
  <Card className={`p-4 ${onClick ? 'cursor-pointer hover:border-[#D4D4D4] transition-colors' : ''}`}>
    <div onClick={onClick}>
      <div className="text-[12px] font-medium text-[#737373]">{label}</div>
      <div className="mt-1.5 flex items-baseline justify-between gap-2">
        <div className="text-2xl font-semibold text-[#252525] tracking-tight">{value}</div>
        {trend && (
          <span
            className={`text-[11px] font-medium px-1.5 py-0.5 rounded ${
              trendPositive ? 'bg-[#ECFDF5] text-[#16803C]' : 'bg-[#FEF2F2] text-[#DC2626]'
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

export const Button = ({
  children,
  variant = 'primary',
  size = 'md',
  onClick,
  disabled,
  className = '',
  type = 'button'
}) => {
  const base =
    'inline-flex items-center justify-center gap-1.5 font-medium rounded-md transition-colors focus:outline-none disabled:opacity-50 disabled:cursor-not-allowed';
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

export const LoadingState = ({ label = 'Loading live data...' }) => (
  <Card className="p-8 flex items-center justify-center gap-2.5 text-[13px] text-[#737373]">
    <RefreshCw className="w-4 h-4 animate-spin text-[#D93636]" />
    <span>{label}</span>
  </Card>
);

export const ErrorBanner = ({ message, onRetry }) => (
  <div className="p-3.5 rounded-lg bg-[#FEF2F2] border border-[#FECACA] flex items-center justify-between gap-3 text-[13px] text-[#991B1B]">
    <div className="flex items-center gap-2 min-w-0">
      <AlertCircle className="w-4 h-4 shrink-0 text-[#DC2626]" />
      <span className="truncate">{message}</span>
    </div>
    {onRetry && (
      <Button variant="secondary" size="sm" onClick={onRetry}>
        <RefreshCw className="w-3.5 h-3.5" /> Retry
      </Button>
    )}
  </div>
);

export const EmptyState = ({ title = 'No records yet', description, action }) => (
  <Card className="p-8 flex flex-col items-center justify-center text-center">
    <Inbox className="w-7 h-7 text-[#D4D4D4] mb-2" />
    <div className="text-[14px] font-medium text-[#252525]">{title}</div>
    {description && <p className="text-[12px] text-[#737373] mt-1 max-w-md">{description}</p>}
    {action && <div className="mt-3">{action}</div>}
  </Card>
);
