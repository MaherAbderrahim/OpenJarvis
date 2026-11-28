import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'motion/react';
import { createPortal } from 'react-dom';
import { Check, Copy, Loader2, X } from 'lucide-react';

// ---------------------------------------------------------------------------
// Data fetching
// ---------------------------------------------------------------------------

export interface AsyncState<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  reload: () => Promise<void>;
}

/**
 * Small data hook: tracks loading / error / data and exposes a `reload`.
 * Errors are stringified here so panels never deal with unknown throwables.
 */
export function useAsyncData<T>(
  loader: () => Promise<T>,
  deps: unknown[] = [],
): AsyncState<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const reload = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await loader();
      if (mounted.current) setData(result);
    } catch (err) {
      if (mounted.current) setError(err instanceof Error ? err.message : String(err));
    } finally {
      if (mounted.current) setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  useEffect(() => {
    void reload();
  }, [reload]);

  return { data, error, loading, reload };
}

/** Normalise the several shapes the API uses for collections. */
export function asRows<T>(payload: unknown, key?: string): T[] {
  if (Array.isArray(payload)) return payload as T[];
  if (payload && typeof payload === 'object') {
    const record = payload as Record<string, unknown>;
    for (const candidate of key ? [key] : []) {
      if (Array.isArray(record[candidate])) return record[candidate] as T[];
    }
    for (const value of Object.values(record)) {
      if (Array.isArray(value)) return value as unknown as T[];
    }
  }
  return [];
}

// ---------------------------------------------------------------------------
// Surfaces
// ---------------------------------------------------------------------------

export function Panel({
  title,
  subtitle,
  icon,
  actions,
  children,
  className = '',
  bodyClassName = '',
}: {
  title?: string;
  subtitle?: string;
  icon?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
}) {
  return (
    <section className={`ap-card ap-card-raised ${className}`}>
      {(title || actions) && (
        <header className="flex items-start gap-3 px-4 pt-4 pb-3">
          {icon && (
            <span
              className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg"
              style={{
                background: 'var(--color-accent-subtle)',
                color: 'var(--color-accent)',
              }}
            >
              {icon}
            </span>
          )}
          <div className="min-w-0 flex-1">
            {title && (
              <h2 className="ap-headline" style={{ color: 'var(--color-text)' }}>
                {title}
              </h2>
            )}
            {subtitle && (
              <p className="ap-caption mt-0.5" style={{ color: 'var(--color-text-secondary)' }}>
                {subtitle}
              </p>
            )}
          </div>
          {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={`px-4 pb-4 ${title ? '' : 'pt-4'} ${bodyClassName}`}>{children}</div>
    </section>
  );
}

export function StatTile({
  label,
  value,
  unit,
  hint,
  tone = 'default',
}: {
  label: string;
  value: ReactNode;
  unit?: string;
  hint?: string;
  tone?: 'default' | 'accent' | 'success' | 'warning' | 'error';
}) {
  const color =
    tone === 'accent'
      ? 'var(--color-accent)'
      : tone === 'success'
        ? 'var(--color-success)'
        : tone === 'warning'
          ? 'var(--color-warning)'
          : tone === 'error'
            ? 'var(--color-error)'
            : 'var(--color-text)';

  return (
    <div
      className="rounded-2xl px-3.5 py-3"
      style={{
        background: 'color-mix(in srgb, var(--color-surface) 58%, transparent)',
        border: '1px solid var(--ap-edge-light)',
      }}
    >
      <div className="ap-micro" style={{ color: 'var(--color-text-secondary)' }}>
        {label}
      </div>
      <div className="mt-1.5 flex items-baseline gap-1">
        <span className="ap-numeric text-[26px] font-semibold leading-none" style={{ color }}>
          {value}
        </span>
        {unit && (
          <span className="ap-caption" style={{ color: 'var(--color-text-tertiary)' }}>
            {unit}
          </span>
        )}
      </div>
      {hint && (
        <div className="ap-caption mt-1.5" style={{ color: 'var(--color-text-tertiary)' }}>
          {hint}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Controls
// ---------------------------------------------------------------------------

export function ActionButton({
  children,
  onClick,
  variant = 'default',
  disabled,
  loading,
  icon,
  title,
  type = 'button',
}: {
  children?: ReactNode;
  onClick?: () => void;
  variant?: 'default' | 'primary' | 'danger';
  disabled?: boolean;
  loading?: boolean;
  icon?: ReactNode;
  title?: string;
  type?: 'button' | 'submit';
}) {
  const cls =
    variant === 'primary' ? 'ap-control ap-control-primary' : variant === 'danger' ? 'ap-control ap-control-danger' : 'ap-control';
  return (
    <button
      type={type}
      title={title}
      onClick={onClick}
      disabled={disabled || loading}
      className={`${cls} ap-press`}
    >
      {loading ? <Loader2 size={13} className="animate-spin" /> : icon}
      {children}
    </button>
  );
}

export interface SegmentedItem<T extends string> {
  value: T;
  label: string;
  icon?: ReactNode;
}

/**
 * Segmented control. The moving pill is a single shared element, so the
 * selection travels with a critically damped spring instead of jumping.
 */
export function Segmented<T extends string>({
  items,
  value,
  onChange,
  className = '',
}: {
  items: SegmentedItem<T>[];
  value: T;
  onChange: (value: T) => void;
  className?: string;
}) {
  const reduceMotion = useReducedMotion();
  return (
    <div
      className={`inline-flex items-center gap-0.5 rounded-xl p-1 ${className}`}
      style={{
        background: 'color-mix(in srgb, var(--color-surface) 55%, transparent)',
        border: '1px solid var(--ap-edge-light)',
      }}
      role="tablist"
    >
      {items.map((item) => {
        const active = item.value === value;
        return (
          <button
            key={item.value}
            role="tab"
            aria-selected={active}
            onClick={() => onChange(item.value)}
            className="relative flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[13px] font-medium"
            style={{ color: active ? 'var(--color-text)' : 'var(--color-text-secondary)' }}
          >
            {active && (
              <motion.span
                layoutId="ap-segmented-pill"
                className="absolute inset-0 rounded-lg"
                style={{
                  background: 'color-mix(in srgb, var(--color-surface) 92%, transparent)',
                  boxShadow: 'var(--ap-shadow-card)',
                }}
                transition={
                  reduceMotion
                    ? { duration: 0.12 }
                    : { type: 'spring', bounce: 0, duration: 0.35 }
                }
              />
            )}
            <span className="relative z-10 flex items-center gap-1.5">
              {item.icon}
              {item.label}
            </span>
          </button>
        );
      })}
    </div>
  );
}

/**
 * Two-step destructive action: the first press arms it, the second commits.
 * Used instead of a modal for anything reversible-ish, and instead of a
 * silent single click for anything destructive.
 */
export function ConfirmButton({
  children,
  confirmLabel = 'Confirm',
  onConfirm,
  disabled,
  loading,
  icon,
}: {
  children: ReactNode;
  confirmLabel?: string;
  onConfirm: () => void;
  disabled?: boolean;
  loading?: boolean;
  icon?: ReactNode;
}) {
  const [armed, setArmed] = useState(false);

  useEffect(() => {
    if (!armed) return;
    const timer = setTimeout(() => setArmed(false), 4000);
    return () => clearTimeout(timer);
  }, [armed]);

  return (
    <button
      type="button"
      disabled={disabled || loading}
      onClick={() => {
        if (armed) {
          setArmed(false);
          onConfirm();
        } else {
          setArmed(true);
        }
      }}
      className="ap-control ap-control-danger ap-press"
      style={armed ? { background: 'color-mix(in srgb, var(--color-error) 22%, transparent)' } : undefined}
    >
      {loading ? <Loader2 size={13} className="animate-spin" /> : armed ? <Check size={13} /> : icon}
      {armed ? confirmLabel : children}
    </button>
  );
}

// ---------------------------------------------------------------------------
// Feedback surfaces
// ---------------------------------------------------------------------------

export function EmptyState({ title, hint, icon }: { title: string; hint?: string; icon?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-4 py-8 text-center">
      {icon && <span style={{ color: 'var(--color-text-tertiary)' }}>{icon}</span>}
      <p className="ap-body" style={{ color: 'var(--color-text-secondary)' }}>
        {title}
      </p>
      {hint && (
        <p className="ap-caption max-w-sm" style={{ color: 'var(--color-text-tertiary)' }}>
          {hint}
        </p>
      )}
    </div>
  );
}

export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div
      className="flex items-center gap-3 rounded-xl px-3 py-2.5"
      style={{
        background: 'color-mix(in srgb, var(--color-error) 10%, transparent)',
        border: '1px solid color-mix(in srgb, var(--color-error) 22%, transparent)',
      }}
    >
      <span className="ap-body" style={{ color: 'var(--color-error)' }}>
        {message}
      </span>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="ap-caption ml-auto shrink-0 cursor-pointer underline"
          style={{ color: 'var(--color-error)' }}
        >
          Retry
        </button>
      )}
    </div>
  );
}

export function StatusPill({
  label,
  tone = 'idle',
}: {
  label: string;
  tone?: 'live' | 'idle' | 'warn' | 'error' | 'accent';
}) {
  const dotClass =
    tone === 'live'
      ? 'ap-dot ap-dot-live'
      : tone === 'warn'
        ? 'ap-dot ap-dot-warn'
        : tone === 'error'
          ? 'ap-dot ap-dot-error'
          : tone === 'accent'
            ? 'ap-dot'
            : 'ap-dot ap-dot-idle';
  const color =
    tone === 'live'
      ? 'var(--color-success)'
      : tone === 'warn'
        ? 'var(--color-warning)'
        : tone === 'error'
          ? 'var(--color-error)'
          : tone === 'accent'
            ? 'var(--color-accent)'
            : 'var(--color-text-secondary)';

  return (
    <span
      className="inline-flex items-center gap-1.5 rounded-full px-2 py-0.5"
      style={{
        background: 'color-mix(in srgb, var(--color-surface) 55%, transparent)',
        border: '1px solid var(--ap-edge-light)',
      }}
    >
      <span className={dotClass} style={tone === 'accent' ? { background: 'var(--color-accent)' } : undefined} />
      <span className="ap-caption" style={{ color }}>
        {label}
      </span>
    </span>
  );
}

export function KeyValue({ items }: { items: Array<[string, ReactNode]> }) {
  return (
    <dl className="divide-y" style={{ borderColor: 'var(--color-border-subtle)' }}>
      {items.map(([key, value]) => (
        <div key={key} className="flex items-baseline gap-4 py-2">
          <dt className="ap-caption w-40 shrink-0" style={{ color: 'var(--color-text-secondary)' }}>
            {key}
          </dt>
          <dd className="ap-body min-w-0 flex-1 break-words" style={{ color: 'var(--color-text)' }}>
            {value}
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** Generic JSON viewer for endpoints whose payload has no dedicated panel. */
export function JsonBlock({ value }: { value: unknown }) {
  const text = useMemo(() => {
    try {
      return JSON.stringify(value, null, 2);
    } catch {
      return String(value);
    }
  }, [value]);

  return (
    <pre
      className="ap-mono max-h-72 overflow-auto rounded-xl p-3"
      style={{
        background: 'color-mix(in srgb, var(--color-text) 5%, transparent)',
        border: '1px solid var(--ap-edge-light)',
        color: 'var(--color-text-secondary)',
        whiteSpace: 'pre-wrap',
        wordBreak: 'break-word',
      }}
    >
      {text}
    </pre>
  );
}

export function CopyButton({ value, label = 'Copy' }: { value: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      className="ap-control ap-press-subtle ap-press"
      onClick={() => {
        void navigator.clipboard?.writeText(value).then(() => {
          setCopied(true);
          setTimeout(() => setCopied(false), 1600);
        });
      }}
    >
      {copied ? <Check size={13} /> : <Copy size={13} />}
      {copied ? 'Copied' : label}
    </button>
  );
}

// ---------------------------------------------------------------------------
// Sheet — a parallel, non-blocking panel. Translucent, offset, no scrim, so
// the flow is never broken. Enters and exits along the same path.
// ---------------------------------------------------------------------------

export function Sheet({
  open,
  onClose,
  title,
  subtitle,
  children,
  width = 520,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  children: ReactNode;
  width?: number;
}) {
  const reduceMotion = useReducedMotion();

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  return createPortal(
    <AnimatePresence>
      {open && (
        <>
          {/* Focused task → dim and push the background back. */}
          <motion.div
            className="ap-scrim fixed inset-0 z-[90]"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={reduceMotion ? { duration: 0.15 } : { duration: 0.25 }}
            onClick={onClose}
          />
          <motion.aside
            role="dialog"
            aria-modal="true"
            aria-label={title}
            className="fixed right-0 top-0 z-[100] flex h-full flex-col"
            style={{ width: `min(${width}px, 92vw)` }}
            initial={reduceMotion ? { opacity: 0 } : { x: '100%', opacity: 0.6 }}
            animate={reduceMotion ? { opacity: 1 } : { x: 0, opacity: 1 }}
            exit={reduceMotion ? { opacity: 0 } : { x: '100%', opacity: 0.6 }}
            transition={
              reduceMotion
                ? { duration: 0.18 }
                : { type: 'spring', bounce: 0.08, duration: 0.38 }
            }
          >
            <div
              className="ap-glass-strong flex h-full flex-col"
              style={{ borderRadius: '18px 0 0 18px', borderRight: 'none' }}
            >
              <header className="flex items-start gap-3 px-5 pt-5 pb-4">
                <div className="min-w-0 flex-1">
                  <h2 className="ap-title" style={{ color: 'var(--color-text)' }}>
                    {title}
                  </h2>
                  {subtitle && (
                    <p className="ap-caption mt-1" style={{ color: 'var(--color-text-secondary)' }}>
                      {subtitle}
                    </p>
                  )}
                </div>
                <button
                  type="button"
                  onClick={onClose}
                  aria-label="Close"
                  className="ap-press ap-press-subtle rounded-lg p-1.5 cursor-pointer"
                  style={{ color: 'var(--color-text-secondary)' }}
                >
                  <X size={16} />
                </button>
              </header>
              <div className="ap-fade-y flex-1 overflow-y-auto px-5 pb-6">{children}</div>
            </div>
          </motion.aside>
        </>
      )}
    </AnimatePresence>,
    document.body,
  );
}

export function Skeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="flex flex-col gap-2">
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="ap-skeleton h-9 w-full" />
      ))}
    </div>
  );
}
