import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  fetchManagedAgents,
  fetchAgentTasks,
  fetchAgentMessages,
  fetchTemplates,
  createManagedAgent,
  pauseManagedAgent,
  resumeManagedAgent,
  runManagedAgent,
  recoverManagedAgent,
  deleteManagedAgent,
  sendAgentMessage,
  fetchLearningLog,
  triggerLearning,
  fetchAgentTraces,
} from '../../lib/api';
import type { ManagedAgent, AgentTask, AgentMessage, AgentTemplate, LearningLogEntry, AgentTrace } from '../../lib/api';
import { getAgentSchedule } from '../../lib/agent-schedule';
import { useT, type TKey } from '../../i18n';

type TFn = ReturnType<typeof useT>;

// ---------------------------------------------------------------------------
// Colors — Catppuccin Mocha
// ---------------------------------------------------------------------------

const C = {
  bg: '#1e1e2e',
  mantle: '#181825',
  surface0: '#313244',
  surface1: '#45475a',
  surface2: '#585b70',
  text: '#cdd6f4',
  subtext1: '#bac2de',
  subtext0: '#a6adc8',
  overlay1: '#7f849c',
  overlay0: '#6c7086',
  accent: '#89b4fa',
  green: '#a6e3a1',
  red: '#f38ba8',
  peach: '#fab387',
  yellow: '#f9e2af',
  border: '#45475a',
};

// ---------------------------------------------------------------------------
// Status helpers
// ---------------------------------------------------------------------------

type AgentStatus =
  | 'idle'
  | 'running'
  | 'paused'
  | 'error'
  | 'archived'
  | 'needs_attention'
  | 'budget_exceeded'
  | 'stalled';

const STATUS_COLOR: Record<AgentStatus, string> = {
  idle: C.green,
  running: C.accent,
  paused: C.overlay0,
  error: C.red,
  archived: C.overlay0,
  needs_attention: C.peach,
  budget_exceeded: C.peach,
  stalled: C.yellow,
};

function statusDotColor(s: string): string {
  return STATUS_COLOR[s as AgentStatus] || C.overlay0;
}

function formatRelativeTime(t: TFn, ts?: number | null): string {
  if (!ts) return t('settings.agents.time.never');
  const diff = Date.now() - ts * 1000;
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return t('settings.agents.time.justNow');
  if (mins < 60) return t('settings.agents.time.minutesAgo', { count: mins });
  const hours = Math.floor(mins / 60);
  if (hours < 24) return t('settings.agents.time.hoursAgo', { count: hours });
  return t('settings.agents.time.daysAgo', { count: Math.floor(hours / 24) });
}

function formatSchedule(t: TFn, type?: string, value?: string): string {
  if (!type || type === 'manual') return t('settings.agents.schedule.manual');
  if (type === 'cron') return value ? t('settings.agents.schedule.cronValue', { value }) : t('settings.agents.schedule.cron');
  if (type === 'interval') return value ? t('settings.agents.schedule.everyValue', { value }) : t('settings.agents.schedule.interval');
  return type;
}

function formatAgentSchedule(t: TFn, agent: ManagedAgent): string {
  const { type, value } = getAgentSchedule(agent);
  return formatSchedule(t, type, value);
}

function statusLabel(t: TFn, status: string): string {
  switch (status) {
    case 'idle': return t('settings.agents.status.idle');
    case 'running': return t('settings.agents.status.running');
    case 'paused': return t('settings.agents.status.paused');
    case 'error': return t('settings.agents.status.error');
    case 'archived': return t('settings.agents.status.archived');
    case 'needs_attention': return t('settings.agents.status.needsAttention');
    case 'budget_exceeded': return t('settings.agents.status.budgetExceeded');
    case 'stalled': return t('settings.agents.status.stalled');
    default: return status.replace('_', ' ');
  }
}

function modeLabel(t: TFn, mode: string): string {
  if (mode === 'queued') return t('settings.agents.mode.queued');
  if (mode === 'immediate') return t('settings.agents.mode.immediate');
  return mode;
}

function formatCost(cost?: number): string {
  if (cost === undefined || cost === null) return '—';
  if (cost < 0.01) return `$${(cost * 100).toFixed(2)}¢`;
  return `$${cost.toFixed(3)}`;
}

// ---------------------------------------------------------------------------
// Launch Wizard
// ---------------------------------------------------------------------------

const AVAILABLE_TOOLS: { id: string; labelKey: TKey }[] = [
  { id: 'web_search', labelKey: 'settings.agents.tool.webSearch' },
  { id: 'code_interpreter', labelKey: 'settings.agents.tool.codeInterpreter' },
  { id: 'file_read', labelKey: 'settings.agents.tool.fileRead' },
  { id: 'shell_exec', labelKey: 'settings.agents.tool.shellExec' },
  { id: 'browser', labelKey: 'settings.agents.tool.browser' },
  { id: 'calculator', labelKey: 'settings.agents.tool.calculator' },
];

interface WizardState {
  step: 1 | 2 | 3;
  templateId: string;
  name: string;
  scheduleType: string;
  scheduleValue: string;
  selectedTools: string[];
  budget: string;
  learningEnabled: boolean;
}

function LaunchWizard({
  apiUrl,
  templates,
  onClose,
  onLaunched,
}: {
  apiUrl: string;
  templates: AgentTemplate[];
  onClose: () => void;
  onLaunched: () => void;
}) {
  const [wizard, setWizard] = useState<WizardState>({
    step: 1,
    templateId: '',
    name: '',
    scheduleType: 'manual',
    scheduleValue: '',
    selectedTools: [],
    budget: '',
    learningEnabled: false,
  });
  const t = useT();
  const [launching, setLaunching] = useState(false);
  const [error, setError] = useState('');

  function update(partial: Partial<WizardState>) {
    setWizard((prev) => ({ ...prev, ...partial }));
  }

  function toggleTool(id: string) {
    const next = wizard.selectedTools.includes(id)
      ? wizard.selectedTools.filter((t) => t !== id)
      : [...wizard.selectedTools, id];
    update({ selectedTools: next });
  }

  function selectTemplate(id: string) {
    const tpl = templates.find((t) => t.id === id);
    update({ templateId: id, name: tpl?.name || wizard.name });
  }

  async function handleLaunch() {
    if (!wizard.name.trim()) { setError(t('settings.agents.wizard.nameRequired')); return; }
    setLaunching(true);
    setError('');
    try {
      const config: Record<string, unknown> = {
        schedule_type: wizard.scheduleType,
        schedule_value: wizard.scheduleValue || undefined,
        tools: wizard.selectedTools,
        learning_enabled: wizard.learningEnabled,
      };
      if (wizard.budget) config.budget = parseFloat(wizard.budget);
      await createManagedAgent(apiUrl, {
        name: wizard.name,
        template_id: wizard.templateId || undefined,
        config,
      });
      onLaunched();
    } catch {
      setError(t('settings.agents.wizard.createFailed'));
    } finally {
      setLaunching(false);
    }
  }

  const overlayStyle: React.CSSProperties = {
    position: 'fixed', inset: 0, zIndex: 50,
    display: 'flex', alignItems: 'center', justifyContent: 'center',
    background: 'rgba(0,0,0,0.6)',
  };
  const dialogStyle: React.CSSProperties = {
    width: '100%', maxWidth: 520, margin: '0 16px',
    background: C.bg, border: `1px solid ${C.border}`,
    borderRadius: 12, display: 'flex', flexDirection: 'column',
    maxHeight: '85vh', overflow: 'hidden',
  };
  const inputStyle: React.CSSProperties = {
    width: '100%', padding: '8px 12px', borderRadius: 6,
    background: C.mantle, border: `1px solid ${C.border}`,
    color: C.text, fontSize: 13, outline: 'none',
    boxSizing: 'border-box',
  };
  const selectStyle: React.CSSProperties = {
    ...inputStyle, cursor: 'pointer',
  };

  return (
    <div style={overlayStyle} onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div style={dialogStyle}>
        {/* Header */}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '16px 20px', borderBottom: `1px solid ${C.border}` }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <span style={{ color: C.accent, fontSize: 16 }}>◈</span>
            <span style={{ color: C.text, fontWeight: 600, fontSize: 15 }}>{t('settings.agents.wizard.title')}</span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            {/* Step indicator */}
            <div style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 12, color: C.overlay0 }}>
              {([1, 2, 3] as const).map((s) => (
                <span key={s} style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                  <span style={{
                    width: 20, height: 20, borderRadius: '50%',
                    display: 'flex', alignItems: 'center', justifyContent: 'center',
                    fontSize: 11, fontWeight: 600,
                    background: wizard.step >= s ? C.accent : C.surface0,
                    color: wizard.step >= s ? C.bg : C.overlay0,
                  }}>
                    {s}
                  </span>
                  {s < 3 && <span style={{ color: C.overlay0 }}>›</span>}
                </span>
              ))}
            </div>
            <button onClick={onClose} style={{ background: 'none', border: 'none', color: C.overlay0, cursor: 'pointer', fontSize: 18, lineHeight: 1, padding: 2 }}>
              ✕
            </button>
          </div>
        </div>

        {/* Body */}
        <div style={{ flex: 1, overflowY: 'auto', padding: '20px' }}>
          {/* Step 1: Template picker */}
          {wizard.step === 1 && (
            <div>
              <p style={{ color: C.subtext0, fontSize: 13, marginBottom: 12 }}>
                {t('settings.agents.wizard.chooseTemplate')}
              </p>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                <button
                  onClick={() => update({ templateId: '' })}
                  style={{
                    textAlign: 'left', padding: 12, borderRadius: 8,
                    background: wizard.templateId === '' ? C.accent + '20' : C.surface0,
                    border: `1px solid ${wizard.templateId === '' ? C.accent : C.border}`,
                    cursor: 'pointer',
                  }}
                >
                  <div style={{ color: C.text, fontSize: 13, fontWeight: 500 }}>{t('settings.agents.wizard.customAgent')}</div>
                  <div style={{ color: C.overlay0, fontSize: 11, marginTop: 2 }}>{t('settings.agents.wizard.customAgentHint')}</div>
                </button>
                {templates.map((t) => (
                  <button
                    key={t.id}
                    onClick={() => selectTemplate(t.id)}
                    style={{
                      textAlign: 'left', padding: 12, borderRadius: 8,
                      background: wizard.templateId === t.id ? C.accent + '20' : C.surface0,
                      border: `1px solid ${wizard.templateId === t.id ? C.accent : C.border}`,
                      cursor: 'pointer',
                    }}
                  >
                    <div style={{ color: C.text, fontSize: 13, fontWeight: 500 }}>{t.name}</div>
                    {t.description && (
                      <div style={{ color: C.overlay0, fontSize: 11, marginTop: 2 }}>{t.description.slice(0, 80)}</div>
                    )}
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Step 2: Config */}
          {wizard.step === 2 && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
              <div>
                <label style={{ display: 'block', color: C.subtext0, fontSize: 12, marginBottom: 6, fontWeight: 500 }}>
                  {t('settings.agents.wizard.name')}
                </label>
                <input
                  style={inputStyle}
                  type="text"
                  placeholder={t('settings.agents.wizard.namePlaceholder')}
                  value={wizard.name}
                  onChange={(e) => update({ name: e.target.value })}
                />
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
                <div>
                  <label style={{ display: 'block', color: C.subtext0, fontSize: 12, marginBottom: 6, fontWeight: 500 }}>
                    {t('settings.agents.wizard.scheduleType')}
                  </label>
                  <select
                    style={selectStyle}
                    value={wizard.scheduleType}
                    onChange={(e) => update({ scheduleType: e.target.value })}
                  >
                    <option value="manual">{t('settings.agents.schedule.manual')}</option>
                    <option value="cron">{t('settings.agents.schedule.cron')}</option>
                    <option value="interval">{t('settings.agents.schedule.interval')}</option>
                  </select>
                </div>
                <div>
                  <label style={{ display: 'block', color: C.subtext0, fontSize: 12, marginBottom: 6, fontWeight: 500 }}>
                    {t('settings.agents.wizard.scheduleValue')}
                  </label>
                  <input
                    style={{ ...inputStyle, opacity: wizard.scheduleType === 'manual' ? 0.4 : 1 }}
                    type="text"
                    placeholder={wizard.scheduleType === 'cron' ? '0 * * * *' : wizard.scheduleType === 'interval' ? '1h' : '—'}
                    value={wizard.scheduleValue}
                    onChange={(e) => update({ scheduleValue: e.target.value })}
                    disabled={wizard.scheduleType === 'manual'}
                  />
                </div>
              </div>

              <div>
                <label style={{ display: 'block', color: C.subtext0, fontSize: 12, marginBottom: 6, fontWeight: 500 }}>
                  {t('settings.agents.wizard.tools')}
                </label>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                  {AVAILABLE_TOOLS.map((tool) => (
                    <label
                      key={tool.id}
                      style={{
                        display: 'flex', alignItems: 'center', gap: 8,
                        padding: '8px 10px', borderRadius: 6, cursor: 'pointer',
                        background: wizard.selectedTools.includes(tool.id) ? C.accent + '15' : C.surface0,
                        border: `1px solid ${wizard.selectedTools.includes(tool.id) ? C.accent + '60' : C.border}`,
                      }}
                    >
                      <input
                        type="checkbox"
                        checked={wizard.selectedTools.includes(tool.id)}
                        onChange={() => toggleTool(tool.id)}
                      />
                      <span style={{ color: C.text, fontSize: 12 }}>{t(tool.labelKey)}</span>
                    </label>
                  ))}
                </div>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
                <div>
                  <label style={{ display: 'block', color: C.subtext0, fontSize: 12, marginBottom: 6, fontWeight: 500 }}>
                    {t('settings.agents.wizard.budget')}
                  </label>
                  <input
                    style={inputStyle}
                    type="number"
                    placeholder={t('settings.agents.wizard.budgetPlaceholder')}
                    min="0"
                    step="0.01"
                    value={wizard.budget}
                    onChange={(e) => update({ budget: e.target.value })}
                  />
                </div>
                <div style={{ display: 'flex', alignItems: 'flex-end' }}>
                  <label style={{
                    display: 'flex', alignItems: 'center', gap: 8,
                    padding: '8px 10px', borderRadius: 6, cursor: 'pointer',
                    background: C.surface0, width: '100%', boxSizing: 'border-box',
                  }}>
                    <input
                      type="checkbox"
                      checked={wizard.learningEnabled}
                      onChange={(e) => update({ learningEnabled: e.target.checked })}
                    />
                    <span style={{ color: C.text, fontSize: 12 }}>{t('settings.agents.wizard.enableLearning')}</span>
                  </label>
                </div>
              </div>
            </div>
          )}

          {/* Step 3: Review */}
          {wizard.step === 3 && (
            <div>
              <p style={{ color: C.subtext0, fontSize: 13, marginBottom: 12 }}>{t('settings.agents.wizard.review')}</p>
              <div style={{ background: C.surface0, borderRadius: 8, padding: 16, border: `1px solid ${C.border}` }}>
                {[
                  [t('settings.agents.review.name'), wizard.name || t('settings.agents.review.unnamed')],
                  [t('settings.agents.review.template'), wizard.templateId ? (templates.find((tpl) => tpl.id === wizard.templateId)?.name ?? wizard.templateId) : t('settings.agents.review.custom')],
                  [t('settings.agents.review.schedule'), formatSchedule(t, wizard.scheduleType, wizard.scheduleValue)],
                  [t('settings.agents.wizard.tools'), wizard.selectedTools.length > 0 ? wizard.selectedTools.join(', ') : t('settings.agents.review.none')],
                  [t('settings.agents.review.budget'), wizard.budget ? `$${wizard.budget}` : t('settings.agents.unlimited')],
                  [t('settings.agents.review.learning'), wizard.learningEnabled ? t('settings.agents.enabled') : t('settings.agents.disabled')],
                ].map(([label, value]) => (
                  <div key={label} style={{ display: 'flex', justifyContent: 'space-between', padding: '6px 0', borderBottom: `1px solid ${C.border}`, fontSize: 13 }}>
                    <span style={{ color: C.overlay0 }}>{label}</span>
                    <span style={{ color: C.text }}>{value}</span>
                  </div>
                ))}
              </div>
              {error && (
                <p style={{ color: C.red, fontSize: 12, marginTop: 10 }}>{error}</p>
              )}
            </div>
          )}
        </div>

        {/* Footer */}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '12px 20px', borderTop: `1px solid ${C.border}` }}>
          <button
            onClick={() => wizard.step > 1 ? update({ step: (wizard.step - 1) as 1 | 2 | 3 }) : onClose()}
            style={{ padding: '8px 16px', borderRadius: 6, border: 'none', background: 'none', color: C.subtext0, cursor: 'pointer', fontSize: 13 }}
          >
            {wizard.step === 1 ? t('common.cancel') : t('common.back')}
          </button>
          {wizard.step < 3 ? (
            <button
              onClick={() => update({ step: (wizard.step + 1) as 2 | 3 })}
              style={{ padding: '8px 16px', borderRadius: 6, border: 'none', background: C.accent, color: C.bg, cursor: 'pointer', fontSize: 13, fontWeight: 600 }}
            >
              {t('common.next')}
            </button>
          ) : (
            <button
              onClick={handleLaunch}
              disabled={launching}
              style={{ padding: '8px 16px', borderRadius: 6, border: 'none', background: C.accent, color: C.bg, cursor: launching ? 'not-allowed' : 'pointer', fontSize: 13, fontWeight: 600, opacity: launching ? 0.7 : 1 }}
            >
              {launching ? t('settings.agents.wizard.launching') : t('settings.agents.wizard.launch')}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Interact Tab (chat interface)
// ---------------------------------------------------------------------------

function InteractTab({ apiUrl, agentId }: { apiUrl: string; agentId: string }) {
  const t = useT();
  const [messages, setMessages] = useState<AgentMessage[]>([]);
  const [input, setInput] = useState('');
  const [mode, setMode] = useState<'immediate' | 'queued'>('queued');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const bottomRef = useRef<HTMLDivElement>(null);

  const loadMessages = useCallback(async () => {
    try {
      const msgs = await fetchAgentMessages(apiUrl, agentId);
      setMessages(msgs);
    } catch {
      // Non-critical
    }
  }, [apiUrl, agentId]);

  useEffect(() => {
    loadMessages();
    const t = setInterval(loadMessages, 5000);
    return () => clearInterval(t);
  }, [loadMessages]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  async function handleSend() {
    if (!input.trim()) return;
    setSending(true);
    setError('');
    try {
      await sendAgentMessage(apiUrl, agentId, input.trim(), mode);
      setInput('');
      await loadMessages();
    } catch {
      setError(t('settings.agents.interact.sendFailed'));
    } finally {
      setSending(false);
    }
  }

  function handleKeyDown(e: React.KeyboardEvent) {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSend(); }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', minHeight: 0 }}>
      {/* Message list */}
      <div style={{ flex: 1, overflowY: 'auto', padding: '0 0 8px 0', display: 'flex', flexDirection: 'column', gap: 8 }}>
        {messages.length === 0 && (
          <div style={{ color: C.overlay0, fontSize: 13, textAlign: 'center', marginTop: 32 }}>
            {t('settings.agents.interact.empty')}
          </div>
        )}
        {messages.map((msg) => {
          const isUser = msg.direction === 'user_to_agent';
          return (
            <div
              key={msg.id}
              style={{
                display: 'flex', flexDirection: isUser ? 'row-reverse' : 'row', gap: 8, alignItems: 'flex-start',
              }}
            >
              <div
                style={{
                  maxWidth: '75%', padding: '8px 12px', borderRadius: 8, fontSize: 13,
                  background: isUser ? C.accent + '25' : C.surface0,
                  border: `1px solid ${isUser ? C.accent + '40' : C.border}`,
                  color: C.text,
                }}
              >
                <div style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{msg.content}</div>
                <div style={{ color: C.overlay0, fontSize: 10, marginTop: 4, textAlign: isUser ? 'right' : 'left' }}>
                  {isUser ? t('settings.agents.interact.you', { mode: modeLabel(t, msg.mode) }) : t('settings.agents.interact.agent')} · {msg.status}
                </div>
              </div>
            </div>
          );
        })}
        <div ref={bottomRef} />
      </div>

      {/* Error */}
      {error && (
        <div style={{ color: C.red, fontSize: 12, padding: '4px 0' }}>{error}</div>
      )}

      {/* Input area */}
      <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end', paddingTop: 8, borderTop: `1px solid ${C.border}` }}>
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 4 }}>
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={t('settings.agents.interact.placeholder')}
            rows={2}
            style={{
              width: '100%', padding: '8px 12px', borderRadius: 6,
              background: C.mantle, border: `1px solid ${C.border}`,
              color: C.text, fontSize: 13, resize: 'none', outline: 'none',
              boxSizing: 'border-box', fontFamily: 'inherit',
            }}
          />
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <span style={{ color: C.overlay0, fontSize: 11 }}>{t('settings.agents.interact.mode')}</span>
            {(['queued', 'immediate'] as const).map((m) => (
              <button
                key={m}
                onClick={() => setMode(m)}
                style={{
                  padding: '2px 8px', borderRadius: 4, fontSize: 11, cursor: 'pointer',
                  border: `1px solid ${mode === m ? C.accent : C.border}`,
                  background: mode === m ? C.accent + '20' : 'none',
                  color: mode === m ? C.accent : C.overlay0,
                }}
              >
                {modeLabel(t, m)}
              </button>
            ))}
          </div>
        </div>
        <button
          onClick={handleSend}
          disabled={sending || !input.trim()}
          style={{
            padding: '10px 16px', borderRadius: 6, border: 'none',
            background: C.accent, color: C.bg, cursor: sending || !input.trim() ? 'not-allowed' : 'pointer',
            fontSize: 13, fontWeight: 600, opacity: sending || !input.trim() ? 0.5 : 1,
            flexShrink: 0,
          }}
        >
          {t('settings.agents.interact.send')}
        </button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Tasks Tab
// ---------------------------------------------------------------------------

function TasksTab({ tasks }: { tasks: AgentTask[] }) {
  const t = useT();
  const taskStatusColor = (s: string) => {
    if (s === 'completed') return C.green;
    if (s === 'failed') return C.red;
    if (s === 'active') return C.accent;
    return C.overlay0;
  };

  if (tasks.length === 0) {
    return <div style={{ color: C.overlay0, fontSize: 13, textAlign: 'center', marginTop: 32 }}>{t('settings.agents.tasks.empty')}</div>;
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      {tasks.map((task) => (
        <div key={task.id} style={{ background: C.surface0, borderRadius: 8, padding: '10px 14px', border: `1px solid ${C.border}` }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span style={{ color: C.text, fontSize: 13, flex: 1, marginRight: 12 }}>{task.description}</span>
            <span style={{
              display: 'inline-block', padding: '2px 8px', borderRadius: 4,
              fontSize: 11, fontWeight: 600, flexShrink: 0,
              background: taskStatusColor(task.status) + '25',
              color: taskStatusColor(task.status),
            }}>
              {task.status}
            </span>
          </div>
          <div style={{ color: C.overlay0, fontSize: 11, marginTop: 4 }}>
            {t('settings.agents.tasks.created', { time: formatRelativeTime(t, task.created_at) })}
          </div>
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Memory Tab
// ---------------------------------------------------------------------------

function MemoryTab({ agent }: { agent: ManagedAgent }) {
  const t = useT();
  return (
    <div>
      <div style={{ color: C.subtext0, fontSize: 12, marginBottom: 8, fontWeight: 500, textTransform: 'uppercase', letterSpacing: '0.05em' }}>
        {t('settings.agents.memory.title')}
      </div>
      <div style={{ background: C.surface0, borderRadius: 8, padding: 14, border: `1px solid ${C.border}` }}>
        <pre style={{
          color: C.text, fontSize: 12, whiteSpace: 'pre-wrap', margin: 0,
          fontFamily: "'JetBrains Mono', 'Fira Code', monospace", lineHeight: 1.6,
        }}>
          {agent.summary_memory || t('settings.agents.memory.empty')}
        </pre>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Overview Tab
// ---------------------------------------------------------------------------

function OverviewTab({ agent, onRun, onPause, onResume, onRecover }: {
  agent: ManagedAgent;
  onRun: () => void;
  onPause: () => void;
  onResume: () => void;
  onRecover: () => void;
}) {
  const t = useT();
  const canPause = agent.status === 'running' || agent.status === 'idle';
  const canResume = agent.status === 'paused';
  const canRecover = agent.status === 'error' || agent.status === 'stalled' || agent.status === 'needs_attention';

  const rowStyle: React.CSSProperties = {
    display: 'flex', justifyContent: 'space-between', alignItems: 'center',
    padding: '6px 0', borderBottom: `1px solid ${C.border}`, fontSize: 13,
  };
  const labelStyle: React.CSSProperties = { color: C.overlay0 };
  const valueStyle: React.CSSProperties = { color: C.text, fontWeight: 500 };

  const statusColor = statusDotColor(agent.status);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      {/* Stats */}
      <div style={{ background: C.surface0, borderRadius: 8, padding: '12px 16px', border: `1px solid ${C.border}` }}>
        <div style={rowStyle}>
          <span style={labelStyle}>{t('settings.agents.overview.status')}</span>
          <span style={{
            display: 'inline-flex', alignItems: 'center', gap: 6,
            padding: '2px 10px', borderRadius: 12, fontSize: 12, fontWeight: 600,
            background: statusColor + '20', color: statusColor,
          }}>
            <span style={{ width: 6, height: 6, borderRadius: '50%', background: statusColor, display: 'inline-block' }} />
            {statusLabel(t, agent.status)}
          </span>
        </div>
        <div style={rowStyle}>
          <span style={labelStyle}>{t('settings.agents.overview.agentType')}</span>
          <span style={valueStyle}>{agent.agent_type}</span>
        </div>
        <div style={rowStyle}>
          <span style={labelStyle}>{t('settings.agents.overview.schedule')}</span>
          <span style={valueStyle}>{formatAgentSchedule(t, agent)}</span>
        </div>
        <div style={rowStyle}>
          <span style={labelStyle}>{t('settings.agents.overview.lastRun')}</span>
          <span style={valueStyle}>{formatRelativeTime(t, agent.last_run_at)}</span>
        </div>
        <div style={rowStyle}>
          <span style={labelStyle}>{t('settings.agents.overview.totalRuns')}</span>
          <span style={valueStyle}>{agent.total_runs ?? 0}</span>
        </div>
        <div style={rowStyle}>
          <span style={labelStyle}>{t('settings.agents.overview.totalCost')}</span>
          <span style={valueStyle}>{formatCost(agent.total_cost)}</span>
        </div>
        <div style={{ ...rowStyle, borderBottom: 'none' }}>
          <span style={labelStyle}>{t('settings.agents.overview.budget')}</span>
          <span style={valueStyle}>{agent.budget !== undefined ? `$${agent.budget}` : t('settings.agents.unlimited')}</span>
        </div>
        {/* Budget progress bar */}
        {agent.budget !== undefined && agent.budget > 0 && (
          <div style={{ padding: '8px 0 0 0' }}>
            <div style={{ width: '100%', background: C.surface0, borderRadius: 4, height: 6, overflow: 'hidden' }}>
              <div
                style={{
                  width: `${Math.min(100, ((agent.total_cost ?? 0) / agent.budget) * 100)}%`,
                  height: '100%',
                  borderRadius: 4,
                  background:
                    ((agent.total_cost ?? 0) / agent.budget) > 0.9
                      ? C.red
                      : ((agent.total_cost ?? 0) / agent.budget) > 0.75
                        ? C.yellow
                        : C.green,
                  transition: 'width 0.3s ease',
                }}
              />
            </div>
          </div>
        )}
      </div>

      {/* Actions */}
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <button
          onClick={onRun}
          style={{
            padding: '8px 14px', borderRadius: 6, border: 'none',
            background: C.green + '25', color: C.green,
            cursor: 'pointer', fontSize: 12, fontWeight: 600,
          }}
        >
          {t('settings.agents.overview.runNow')}
        </button>
        {canPause && (
          <button
            onClick={onPause}
            style={{
              padding: '8px 14px', borderRadius: 6, border: 'none',
              background: C.yellow + '25', color: C.yellow,
              cursor: 'pointer', fontSize: 12, fontWeight: 600,
            }}
          >
            {t('settings.agents.overview.pause')}
          </button>
        )}
        {canResume && (
          <button
            onClick={onResume}
            style={{
              padding: '8px 14px', borderRadius: 6, border: 'none',
              background: C.accent + '25', color: C.accent,
              cursor: 'pointer', fontSize: 12, fontWeight: 600,
            }}
          >
            {t('settings.agents.overview.resume')}
          </button>
        )}
        {canRecover && (
          <button
            onClick={onRecover}
            style={{
              padding: '8px 14px', borderRadius: 6, border: 'none',
              background: C.peach + '25', color: C.peach,
              cursor: 'pointer', fontSize: 12, fontWeight: 600,
            }}
          >
            {t('settings.agents.overview.recover')}
          </button>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Learning Tab
// ---------------------------------------------------------------------------

function LearningTabContent({
  apiUrl,
  agentId,
  learningEnabled,
}: {
  apiUrl: string;
  agentId: string;
  learningEnabled: boolean;
}) {
  const [logs, setLogs] = useState<LearningLogEntry[]>([]);
  const t = useT();
  const [triggering, setTriggering] = useState(false);

  useEffect(() => {
    fetchLearningLog(apiUrl, agentId).then(setLogs).catch(() => {});
  }, [apiUrl, agentId]);

  async function handleTrigger() {
    setTriggering(true);
    try {
      await triggerLearning(apiUrl, agentId);
      setTimeout(() => fetchLearningLog(apiUrl, agentId).then(setLogs).catch(() => {}), 1000);
    } catch {
      // ignore
    } finally {
      setTriggering(false);
    }
  }

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span style={{ color: C.subtext0, fontSize: 12, fontWeight: 500, textTransform: 'uppercase', letterSpacing: '0.05em' }}>
            {t('settings.agents.review.learning')}
          </span>
          <span style={{
            fontSize: 11, padding: '1px 8px', borderRadius: 8,
            background: learningEnabled ? C.green + '25' : C.surface0,
            color: learningEnabled ? C.green : C.overlay0,
          }}>
            {learningEnabled ? t('settings.agents.enabled') : t('settings.agents.disabled')}
          </span>
        </div>
        <button
          onClick={handleTrigger}
          disabled={triggering}
          style={{
            padding: '6px 12px', borderRadius: 6, border: 'none',
            background: C.accent, color: C.bg, cursor: triggering ? 'not-allowed' : 'pointer',
            fontSize: 12, fontWeight: 600, opacity: triggering ? 0.6 : 1,
          }}
        >
          {triggering ? t('settings.agents.learning.running') : t('settings.agents.learning.run')}
        </button>
      </div>
      {logs.length === 0 ? (
        <div style={{ color: C.overlay0, fontSize: 13, textAlign: 'center', marginTop: 32 }}>
          {t('settings.agents.learning.empty')}
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {logs.map((entry) => (
            <div key={entry.id} style={{
              background: C.surface0, borderRadius: 8, padding: '10px 14px',
              border: `1px solid ${C.border}`,
            }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                <span style={{
                  fontSize: 11, padding: '1px 8px', borderRadius: 4,
                  background: C.accent + '20', color: C.accent,
                }}>
                  {entry.event_type}
                </span>
                <span style={{ color: C.overlay0, fontSize: 11 }}>
                  {formatRelativeTime(t, entry.created_at)}
                </span>
              </div>
              {entry.description && (
                <div style={{ color: C.subtext0, fontSize: 12, marginTop: 4 }}>
                  {entry.description}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Logs Tab (execution traces)
// ---------------------------------------------------------------------------

function LogsTabContent({ apiUrl, agentId }: { apiUrl: string; agentId: string }) {
  const t = useT();
  const [traces, setTraces] = useState<AgentTrace[]>([]);

  useEffect(() => {
    fetchAgentTraces(apiUrl, agentId).then(setTraces).catch(() => {});
  }, [apiUrl, agentId]);

  if (traces.length === 0) {
    return (
      <div style={{ color: C.overlay0, fontSize: 13, textAlign: 'center', marginTop: 32 }}>
        {t('settings.agents.logs.empty')}
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
        <span style={{ color: C.subtext0, fontSize: 12, fontWeight: 500, textTransform: 'uppercase', letterSpacing: '0.05em' }}>
          {t('settings.agents.logs.title')}
        </span>
        <span style={{ color: C.overlay0, fontSize: 11 }}>
          {traces.length === 1
            ? t('settings.agents.logs.count.one', { count: traces.length })
            : t('settings.agents.logs.count.other', { count: traces.length })}
        </span>
      </div>
      {traces.map((trace) => (
        <div key={trace.id} style={{
          background: C.surface0, borderRadius: 8, padding: '10px 14px',
          border: `1px solid ${C.border}`,
        }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span style={{
                width: 8, height: 8, borderRadius: '50%', display: 'inline-block',
                background: trace.outcome === 'success' ? C.green : C.red,
              }} />
              <span style={{ color: C.text, fontSize: 13 }}>{trace.outcome}</span>
            </div>
            <span style={{ color: C.overlay0, fontSize: 11 }}>
              {formatRelativeTime(t, trace.started_at)}
            </span>
          </div>
          <div style={{ display: 'flex', gap: 12, marginTop: 4, fontSize: 11, color: C.overlay0 }}>
            <span>{trace.duration.toFixed(1)}s</span>
            <span>{trace.steps === 1 ? t('settings.agents.logs.steps.one', { count: trace.steps }) : t('settings.agents.logs.steps.other', { count: trace.steps })}</span>
          </div>
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Detail Panel (tabbed)
// ---------------------------------------------------------------------------

type DetailTab = 'overview' | 'interact' | 'tasks' | 'memory' | 'learning' | 'logs';

const DETAIL_TABS: { id: DetailTab; labelKey: TKey }[] = [
  { id: 'overview', labelKey: 'settings.agents.tab.overview' },
  { id: 'interact', labelKey: 'settings.agents.tab.interact' },
  { id: 'tasks', labelKey: 'settings.agents.tab.tasks' },
  { id: 'memory', labelKey: 'settings.agents.tab.memory' },
  { id: 'learning', labelKey: 'settings.agents.tab.learning' },
  { id: 'logs', labelKey: 'settings.agents.tab.logs' },
];

function DetailPanel({
  apiUrl,
  agent,
  tasks,
  onRun,
  onPause,
  onResume,
  onRecover,
}: {
  apiUrl: string;
  agent: ManagedAgent;
  tasks: AgentTask[];
  onRun: (id: string) => void;
  onPause: (id: string) => void;
  onResume: (id: string) => void;
  onRecover: (id: string) => void;
}) {
  const t = useT();
  const [activeTab, setActiveTab] = useState<DetailTab>('overview');
  const dotColor = statusDotColor(agent.status);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      {/* Agent header */}
      <div style={{ marginBottom: 16 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
          <span style={{ width: 10, height: 10, borderRadius: '50%', background: dotColor, display: 'inline-block', flexShrink: 0 }} />
          <h2 style={{ color: C.text, fontSize: 18, fontWeight: 700, margin: 0 }}>{agent.name}</h2>
        </div>
        <div style={{ color: C.overlay0, fontSize: 12 }}>
          {t('settings.agents.headerMeta', { type: agent.agent_type, schedule: formatAgentSchedule(t, agent), lastRun: formatRelativeTime(t, agent.last_run_at) })}
        </div>
      </div>

      {/* Tab bar */}
      <div style={{ display: 'flex', gap: 2, marginBottom: 16, borderBottom: `1px solid ${C.border}`, paddingBottom: 0 }}>
        {DETAIL_TABS.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id)}
            style={{
              padding: '6px 14px', border: 'none', borderRadius: '6px 6px 0 0',
              background: activeTab === tab.id ? C.surface0 : 'none',
              color: activeTab === tab.id ? C.text : C.overlay0,
              cursor: 'pointer', fontSize: 13, fontWeight: activeTab === tab.id ? 600 : 400,
              borderBottom: activeTab === tab.id ? `2px solid ${C.accent}` : '2px solid transparent',
              marginBottom: -1,
            }}
          >
            {t(tab.labelKey)}
          </button>
        ))}
      </div>

      {/* Tab content */}
      <div style={{ flex: 1, overflowY: 'auto', minHeight: 0 }}>
        {activeTab === 'overview' && (
          <OverviewTab
            agent={agent}
            onRun={() => onRun(agent.id)}
            onPause={() => onPause(agent.id)}
            onResume={() => onResume(agent.id)}
            onRecover={() => onRecover(agent.id)}
          />
        )}
        {activeTab === 'interact' && <InteractTab apiUrl={apiUrl} agentId={agent.id} />}
        {activeTab === 'tasks' && <TasksTab tasks={tasks} />}
        {activeTab === 'memory' && <MemoryTab agent={agent} />}
        {activeTab === 'learning' && (
          <LearningTabContent apiUrl={apiUrl} agentId={agent.id} learningEnabled={!!agent.learning_enabled} />
        )}
        {activeTab === 'logs' && (
          <LogsTabContent apiUrl={apiUrl} agentId={agent.id} />
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main AgentsPanel
// ---------------------------------------------------------------------------

interface Props {
  apiUrl: string;
}

export function AgentsPanel({ apiUrl }: Props) {
  const t = useT();
  const [agents, setAgents] = useState<ManagedAgent[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [tasks, setTasks] = useState<AgentTask[]>([]);
  const [templates, setTemplates] = useState<AgentTemplate[]>([]);
  const [loading, setLoading] = useState(true);
  const [showWizard, setShowWizard] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const fetched = await fetchManagedAgents(apiUrl);
      setAgents(fetched);
    } catch {
      // Non-critical
    } finally {
      setLoading(false);
    }
  }, [apiUrl]);

  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 10_000);
    return () => clearInterval(t);
  }, [refresh]);

  useEffect(() => {
    fetchTemplates(apiUrl).then(setTemplates).catch(() => {});
  }, [apiUrl]);

  useEffect(() => {
    if (selectedId) {
      fetchAgentTasks(apiUrl, selectedId).then(setTasks).catch(() => setTasks([]));
    }
  }, [apiUrl, selectedId]);

  const handlePause = useCallback(async (id: string) => {
    await pauseManagedAgent(apiUrl, id).catch(() => {});
    refresh();
  }, [apiUrl, refresh]);

  const handleResume = useCallback(async (id: string) => {
    await resumeManagedAgent(apiUrl, id).catch(() => {});
    refresh();
  }, [apiUrl, refresh]);

  const handleRun = useCallback(async (id: string) => {
    await runManagedAgent(apiUrl, id).catch(() => {});
    refresh();
  }, [apiUrl, refresh]);

  const handleRecover = useCallback(async (id: string) => {
    await recoverManagedAgent(apiUrl, id).catch(() => {});
    refresh();
  }, [apiUrl, refresh]);

  const handleDelete = useCallback(async (id: string) => {
    if (!confirm(t('settings.agents.deleteConfirm'))) return;
    await deleteManagedAgent(apiUrl, id).catch(() => {});
    if (selectedId === id) setSelectedId(null);
    refresh();
  }, [apiUrl, selectedId, refresh, t]);

  const selected = agents.find((a) => a.id === selectedId) ?? null;

  if (loading) {
    return (
      <div style={{ padding: 40, color: C.overlay0, textAlign: 'center' }}>
        {t('settings.agents.loading')}
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', height: '100%', minHeight: 0 }}>
      {/* Left panel — agent list */}
      <div style={{ width: 300, flexShrink: 0, borderRight: `1px solid ${C.border}`, display: 'flex', flexDirection: 'column' }}>
        {/* Header */}
        <div style={{ padding: '12px 14px', borderBottom: `1px solid ${C.border}`, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span style={{ color: C.text, fontSize: 14, fontWeight: 600 }}>{t('settings.agents.listTitle', { count: agents.length })}</span>
          <button
            onClick={() => setShowWizard(true)}
            style={{
              padding: '5px 12px', borderRadius: 6, border: 'none',
              background: C.accent, color: C.bg,
              cursor: 'pointer', fontSize: 12, fontWeight: 600,
            }}
          >
            {t('settings.agents.launchButton')}
          </button>
        </div>

        {/* Agent list */}
        <div style={{ flex: 1, overflowY: 'auto', padding: '8px 10px' }}>
          {agents.map((a) => {
            const dot = statusDotColor(a.status);
            const isSelected = selectedId === a.id;
            return (
              <div
                key={a.id}
                onClick={() => setSelectedId(a.id)}
                style={{
                  padding: '10px 12px', borderRadius: 8, marginBottom: 6,
                  cursor: 'pointer', border: `1px solid ${isSelected ? C.accent : C.border}`,
                  background: isSelected ? C.accent + '10' : C.surface0,
                  transition: 'border-color 0.15s',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
                    <span style={{ width: 8, height: 8, borderRadius: '50%', background: dot, flexShrink: 0, display: 'inline-block' }} />
                    <span style={{ color: C.text, fontSize: 13, fontWeight: 500, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {a.name}
                    </span>
                  </div>
                  <button
                    onClick={(e) => { e.stopPropagation(); handleDelete(a.id); }}
                    style={{
                      background: 'none', border: 'none', color: C.overlay0,
                      cursor: 'pointer', fontSize: 14, padding: '0 2px', flexShrink: 0, lineHeight: 1,
                    }}
                    title={t('settings.agents.deleteTitle')}
                  >
                    ×
                  </button>
                </div>
                <div style={{ color: C.overlay0, fontSize: 11, marginTop: 4 }}>
                  {formatAgentSchedule(t, a)}
                </div>
                <div style={{ color: C.overlay1, fontSize: 11, marginTop: 2 }}>
                  {t('settings.agents.lastRun', { time: formatRelativeTime(t, a.last_run_at) })}
                </div>
              </div>
            );
          })}
          {agents.length === 0 && (
            <div style={{ color: C.overlay0, fontSize: 13, textAlign: 'center', marginTop: 40 }}>
              {t('settings.agents.empty')}<br />
              <span style={{ fontSize: 12 }}>{t('settings.agents.emptyHint')}</span>
            </div>
          )}
        </div>
      </div>

      {/* Right panel — detail */}
      <div style={{ flex: 1, overflowY: 'auto', padding: 20, minWidth: 0 }}>
        {selected ? (
          <DetailPanel
            apiUrl={apiUrl}
            agent={selected}
            tasks={tasks}
            onRun={handleRun}
            onPause={handlePause}
            onResume={handleResume}
            onRecover={handleRecover}
          />
        ) : (
          <div style={{ color: C.overlay0, textAlign: 'center', marginTop: 80, fontSize: 14 }}>
            {t('settings.agents.select')}
          </div>
        )}
      </div>

      {/* Launch wizard */}
      {showWizard && (
        <LaunchWizard
          apiUrl={apiUrl}
          templates={templates}
          onClose={() => setShowWizard(false)}
          onLaunched={() => { setShowWizard(false); refresh(); }}
        />
      )}
    </div>
  );
}
