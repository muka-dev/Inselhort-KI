import { Sparkles, MessageSquare, ArrowRight } from 'lucide-react';
import { SOURCE_CATALOG } from '../../types/connectors';
import { useT, type TKey } from '../../i18n';

// ---------------------------------------------------------------------------
// Starter queries
// ---------------------------------------------------------------------------

function getStarterQueries(connectedSources: string[], t: (key: TKey) => string): string[] {
  const queries: string[] = [];
  const has = (id: string) => connectedSources.includes(id);

  if (has('gmail') || has('gmail_imap')) {
    queries.push(t('datasources.ready.starter.email'));
  }
  if (has('gcalendar')) {
    queries.push(t('datasources.ready.starter.calendar'));
  }
  if (has('slack')) {
    queries.push(t('datasources.ready.starter.slack'));
  }
  if (has('gdrive') || has('notion') || has('obsidian')) {
    queries.push(t('datasources.ready.starter.notes'));
  }
  if (has('imessage')) {
    queries.push(t('datasources.ready.starter.imessage'));
  }
  if (has('gcontacts')) {
    queries.push(t('datasources.ready.starter.contacts'));
  }
  if (has('granola')) {
    queries.push(t('datasources.ready.starter.meetings'));
  }

  // Fallback defaults
  if (queries.length === 0) {
    return [
      t('datasources.ready.starter.default_focus'),
      t('datasources.ready.starter.default_activity'),
      t('datasources.ready.starter.default_update'),
    ];
  }

  return queries.slice(0, 3);
}

// ---------------------------------------------------------------------------
// StarterCard
// ---------------------------------------------------------------------------

function StarterCard({
  query,
  onSelect,
}: {
  query: string;
  onSelect: (q: string) => void;
}) {
  return (
    <button
      onClick={() => onSelect(query)}
      className="flex items-center justify-between gap-3 w-full px-4 py-3 rounded-xl text-left transition-all group"
      style={{
        background: 'var(--color-surface)',
        border: '1px solid var(--color-border)',
      }}
    >
      <div className="flex items-center gap-3">
        <MessageSquare size={16} style={{ color: 'var(--color-accent)', flexShrink: 0 }} />
        <span className="text-sm" style={{ color: 'var(--color-text)' }}>
          {query}
        </span>
      </div>
      <ArrowRight
        size={14}
        className="shrink-0 opacity-0 group-hover:opacity-100 transition-opacity"
        style={{ color: 'var(--color-text-tertiary)' }}
      />
    </button>
  );
}

// ---------------------------------------------------------------------------
// ReadyScreen
// ---------------------------------------------------------------------------

export function ReadyScreen({
  connectedSources,
  onStart,
}: {
  connectedSources: string[];
  onStart: (query?: string) => void;
}) {
  const t = useT();
  const starters = getStarterQueries(connectedSources, t);

  const connectedCards = connectedSources
    .map((id) => SOURCE_CATALOG.find((c) => c.connector_id === id))
    .filter(Boolean);

  return (
    <div className="flex flex-col items-center text-center h-full justify-center gap-6">
      {/* Icon */}
      <div
        className="w-20 h-20 rounded-2xl flex items-center justify-center"
        style={{ background: 'var(--color-accent-subtle)', color: 'var(--color-accent)' }}
      >
        <Sparkles size={36} />
      </div>

      {/* Headline */}
      <div>
        <h2 className="text-2xl font-bold mb-2" style={{ color: 'var(--color-text)' }}>
          {t('datasources.ready.title')}
        </h2>
        <p className="text-sm max-w-sm" style={{ color: 'var(--color-text-secondary)' }}>
          {connectedCards.length > 0
            ? connectedCards.length !== 1
              ? t('datasources.ready.connected.other', { count: connectedCards.length, names: connectedCards.map((c) => c!.display_name).join(', ') })
              : t('datasources.ready.connected.one', { count: connectedCards.length, names: connectedCards.map((c) => c!.display_name).join(', ') })
            : t('datasources.ready.ai_ready')}
          {' '}{t('datasources.ready.ask_anything')}
        </p>
      </div>

      {/* Starter queries */}
      <div className="w-full max-w-sm flex flex-col gap-2">
        <p className="text-xs font-semibold uppercase tracking-wider mb-1 text-left"
          style={{ color: 'var(--color-text-tertiary)' }}>
          {t('datasources.ready.try_asking')}
        </p>
        {starters.map((q) => (
          <StarterCard key={q} query={q} onSelect={onStart} />
        ))}
      </div>

      {/* Open Chat button */}
      <button
        onClick={() => onStart()}
        className="px-8 py-3 rounded-xl font-semibold text-sm transition-all"
        style={{ background: 'var(--color-accent)', color: 'var(--color-on-accent)' }}
      >
        {t('datasources.ready.open_chat')}
      </button>
    </div>
  );
}
