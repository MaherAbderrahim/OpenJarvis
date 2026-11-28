import { useMemo, useState } from 'react';
import { toast } from 'sonner';
import {
  Activity,
  AlertTriangle,
  Bell,
  Coins,
  Gauge,
  GraduationCap,
  Mic,
  RefreshCw,
  ShieldCheck,
  TrendingUp,
  Wrench,
} from 'lucide-react';
import { consoleApi, type PendingApproval, type TraceRow } from '../../../lib/console-api';
import {
  ActionButton,
  ConfirmButton,
  EmptyState,
  ErrorNote,
  JsonBlock,
  KeyValue,
  Panel,
  Segmented,
  Sheet,
  Skeleton,
  StatTile,
  StatusPill,
  asRows,
  useAsyncData,
} from '../ConsoleKit';

// ---------------------------------------------------------------------------
// Telemetry & traces
// ---------------------------------------------------------------------------

export function TelemetrySection() {
  const [tab, setTab] = useState<'stats' | 'traces'>('stats');
  const stats = useAsyncData(() => consoleApi.telemetryStats(), []);
  const energy = useAsyncData(() => consoleApi.energy(), []);
  const traces = useAsyncData(() => consoleApi.traces(40), []);
  const [openTrace, setOpenTrace] = useState<TraceRow | null>(null);

  const traceRows = useMemo(() => asRows<TraceRow>(traces.data, 'traces'), [traces.data]);
  const statsData = stats.data ?? {};
  const energyData = energy.data ?? {};

  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile label="Requêtes" value={String(statsData.total_requests ?? 0)} tone="accent" />
        <StatTile label="Tokens" value={Number(statsData.total_tokens ?? 0).toLocaleString()} />
        <StatTile
          label="Latence ITL"
          value={Number(statsData.avg_mean_itl_ms ?? 0).toFixed(1)}
          unit="ms"
          tone={Number(statsData.avg_mean_itl_ms ?? 0) > 200 ? 'warning' : 'default'}
          hint={`p95 ${Number(statsData.avg_p95_itl_ms ?? 0).toFixed(1)} ms`}
        />
        <StatTile
          label="Débit"
          value={Number(statsData.avg_throughput_tok_per_sec ?? 0).toFixed(1)}
          unit="tok/s"
          tone="success"
          hint={`GPU ${Number(statsData.avg_gpu_utilization_pct ?? 0).toFixed(0)} %`}
        />
      </div>

      <Panel
        title="Télémétrie"
        icon={<Activity size={15} />}
        actions={
          <>
            <Segmented
              items={[
                { value: 'stats', label: 'Statistiques' },
                { value: 'traces', label: 'Traces' },
              ]}
              value={tab}
              onChange={setTab}
            />
            <ConfirmButton
              icon={<RefreshCw size={13} />}
              confirmLabel="Réinitialiser ?"
              onConfirm={() => {
                void consoleApi
                  .resetTelemetry()
                  .then(() => {
                    toast.success('Télémétrie réinitialisée');
                    void stats.reload();
                    void energy.reload();
                  })
                  .catch((err) =>
                    toast.error(err instanceof Error ? err.message : 'Réinitialisation impossible'),
                  );
              }}
            >
              Reset
            </ConfirmButton>
          </>
        }
      >
        {tab === 'stats' ? (
          <div className="flex flex-col gap-4">
            {stats.loading ? (
              <Skeleton rows={3} />
            ) : stats.error ? (
              <ErrorNote message={stats.error} onRetry={stats.reload} />
            ) : (
              <KeyValue
                items={Object.entries(statsData)
                  .filter(([, value]) => typeof value !== 'object')
                  .slice(0, 12)
                  .map(([key, value]) => [key, String(value)])}
              />
            )}
            {energy.loading ? (
              <Skeleton rows={2} />
            ) : energy.error ? (
              <ErrorNote message={energy.error} onRetry={energy.reload} />
            ) : (
              <JsonBlock value={energyData} />
            )}
          </div>
        ) : traces.loading ? (
          <Skeleton rows={4} />
        ) : traces.error ? (
          <ErrorNote message={traces.error} onRetry={traces.reload} />
        ) : traceRows.length === 0 ? (
          <EmptyState title="Aucune trace" hint="Les traces d'exécution apparaîtront ici." />
        ) : (
          <ul className="flex flex-col gap-1.5">
            {traceRows.map((trace, index) => {
              const id = String(trace.id ?? trace.trace_id ?? index);
              return (
                <li
                  key={id}
                  className="flex items-center gap-3 rounded-xl px-3 py-2"
                  style={{
                    background: 'color-mix(in srgb, var(--color-surface) 50%, transparent)',
                    border: '1px solid var(--ap-edge-light)',
                  }}
                >
                  <span className="ap-mono flex-1 truncate">{id}</span>
                  <span className="ap-caption" style={{ color: 'var(--color-text-tertiary)' }}>
                    {String(trace.agent ?? trace.model ?? '')}
                  </span>
                  <span className="ap-caption ap-numeric" style={{ color: 'var(--color-text-tertiary)' }}>
                    {Number(trace.duration_ms ?? 0).toFixed(0)} ms
                  </span>
                  <ActionButton onClick={() => setOpenTrace(trace)}>Détail</ActionButton>
                </li>
              );
            })}
          </ul>
        )}
      </Panel>

      <Sheet
        open={openTrace !== null}
        onClose={() => setOpenTrace(null)}
        title="Trace"
        subtitle={String(openTrace?.id ?? openTrace?.trace_id ?? '')}
      >
        <JsonBlock value={openTrace ?? {}} />
      </Sheet>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Security & tools
// ---------------------------------------------------------------------------

export function SecuritySection() {
  const scan = useAsyncData(() => consoleApi.securityScan(), []);
  const tools = useAsyncData(() => consoleApi.tools(), []);
  const speech = useAsyncData(() => consoleApi.speechHealth(), []);
  const tts = useAsyncData(() => consoleApi.ttsHealth(), []);

  const toolRows = useMemo(() => asRows<Record<string, unknown>>(tools.data, 'tools'), [tools.data]);

  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile
          label="Analyse"
          value={scan.loading ? '…' : scan.error ? 'Erreur' : 'OK'}
          tone={scan.error ? 'error' : 'success'}
        />
        <StatTile label="Outils" value={toolRows.length} tone="accent" />
        <StatTile
          label="Voix"
          value={tts.loading ? '…' : tts.error ? 'Indisponible' : 'Prête'}
          tone={tts.error ? 'warning' : 'success'}
        />
        <StatTile
          label="Transcription"
          value={speech.loading ? '…' : speech.error ? 'Indisponible' : 'Prête'}
          tone={speech.error ? 'warning' : 'success'}
        />
      </div>

      <Panel
        title="Analyse de sécurité"
        subtitle="Ce que le runtime voit de votre environnement"
        icon={<ShieldCheck size={15} />}
        actions={
          <ActionButton icon={<RefreshCw size={13} />} onClick={() => void scan.reload()}>
            Relancer
          </ActionButton>
        }
      >
        {scan.loading ? (
          <Skeleton rows={3} />
        ) : scan.error ? (
          <ErrorNote message={scan.error} onRetry={scan.reload} />
        ) : (
          <JsonBlock value={scan.data ?? {}} />
        )}
      </Panel>

      <Panel title="Outils disponibles" icon={<Wrench size={15} />}>
        {tools.loading ? (
          <Skeleton rows={3} />
        ) : tools.error ? (
          <ErrorNote message={tools.error} onRetry={tools.reload} />
        ) : toolRows.length === 0 ? (
          <EmptyState title="Aucun outil exposé" hint="Vérifiez la section tools de votre config." />
        ) : (
          <ul className="flex flex-wrap gap-2">
            {toolRows.map((tool, index) => (
              <li
                key={String(tool.name ?? index)}
                className="ap-caption rounded-full px-3 py-1.5"
                style={{
                  background: 'color-mix(in srgb, var(--color-surface) 58%, transparent)',
                  border: '1px solid var(--ap-edge-light)',
                  color: 'var(--color-text)',
                }}
                title={String(tool.description ?? '')}
              >
                {String(tool.name ?? index)}
              </li>
            ))}
          </ul>
        )}
      </Panel>

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Voix (TTS)" icon={<Mic size={15} />}>
          <JsonBlock value={tts.data ?? {}} />
        </Panel>
        <Panel title="Transcription (STT)" icon={<Mic size={15} />}>
          <JsonBlock value={speech.data ?? {}} />
        </Panel>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Budget & learning
// ---------------------------------------------------------------------------

export function BudgetSection() {
  const budget = useAsyncData(() => consoleApi.budget(), []);
  const learning = useAsyncData(() => consoleApi.learningStats(), []);
  const policy = useAsyncData(() => consoleApi.learningPolicy(), []);
  const [maxTokens, setMaxTokens] = useState('');
  const [maxRequests, setMaxRequests] = useState('');

  const limits = (budget.data?.limits ?? {}) as Record<string, unknown>;
  const usage = (budget.data?.usage ?? {}) as Record<string, unknown>;

  const save = async () => {
    try {
      await consoleApi.setBudgetLimits({
        max_tokens_per_day: maxTokens.trim() ? Number(maxTokens) : undefined,
        max_requests_per_hour: maxRequests.trim() ? Number(maxRequests) : undefined,
      });
      toast.success('Limites mises à jour');
      await budget.reload();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Mise à jour impossible');
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <Panel
        title="Budget"
        subtitle="Garde-fous sur la consommation de tokens"
        icon={<Coins size={15} />}
      >
        {budget.loading ? (
          <Skeleton rows={3} />
        ) : budget.error ? (
          <ErrorNote message={budget.error} onRetry={budget.reload} />
        ) : (
          <div className="flex flex-col gap-4">
            <KeyValue
              items={[
                ...Object.entries(limits).map(
                  ([key, value]): [string, string] => [key, String(value)],
                ),
                ...Object.entries(usage).map(
                  ([key, value]): [string, string] => [`usage.${key}`, String(value)],
                ),
              ]}
            />
            <div className="flex flex-wrap items-end gap-2">
              <label className="flex flex-1 flex-col gap-1">
                <span className="ap-caption" style={{ color: 'var(--color-text-secondary)' }}>
                  Tokens max / jour
                </span>
                <input
                  className="ap-field"
                  inputMode="numeric"
                  placeholder={String(limits.max_tokens_per_day ?? '')}
                  value={maxTokens}
                  onChange={(e) => setMaxTokens(e.target.value)}
                />
              </label>
              <label className="flex flex-1 flex-col gap-1">
                <span className="ap-caption" style={{ color: 'var(--color-text-secondary)' }}>
                  Requêtes max / heure
                </span>
                <input
                  className="ap-field"
                  inputMode="numeric"
                  placeholder={String(limits.max_requests_per_hour ?? '')}
                  value={maxRequests}
                  onChange={(e) => setMaxRequests(e.target.value)}
                />
              </label>
              <ActionButton variant="primary" onClick={() => void save()}>
                Appliquer
              </ActionButton>
            </div>
          </div>
        )}
      </Panel>

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Apprentissage" icon={<GraduationCap size={15} />}>
          {learning.loading ? (
            <Skeleton rows={3} />
          ) : learning.error ? (
            <ErrorNote message={learning.error} onRetry={learning.reload} />
          ) : (
            <JsonBlock value={learning.data ?? {}} />
          )}
        </Panel>
        <Panel title="Politique d'optimisation" icon={<TrendingUp size={15} />}>
          {policy.loading ? (
            <Skeleton rows={3} />
          ) : policy.error ? (
            <ErrorNote message={policy.error} onRetry={policy.reload} />
          ) : (
            <JsonBlock value={policy.data ?? {}} />
          )}
        </Panel>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Digest
// ---------------------------------------------------------------------------

export function DigestSection() {
  const schedule = useAsyncData(() => consoleApi.digestSchedule(), []);
  const digest = useAsyncData(() => consoleApi.digest().catch(() => null), []);
  const history = useAsyncData(() => consoleApi.digestHistory(), []);
  const [cron, setCron] = useState('');
  const [busy, setBusy] = useState(false);

  const enabled = Boolean(schedule.data?.enabled);
  const currentCron = String(schedule.data?.cron ?? '');

  const toggle = async (next: boolean) => {
    setBusy(true);
    try {
      await consoleApi.setDigestSchedule(next, cron.trim() || currentCron);
      toast.success(next ? 'Digest activé' : 'Digest désactivé');
      await schedule.reload();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Mise à jour impossible');
    } finally {
      setBusy(false);
    }
  };

  const generate = async () => {
    setBusy(true);
    try {
      await consoleApi.generateDigest();
      toast.success('Digest généré');
      await digest.reload();
      await history.reload();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Génération impossible');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <Panel
        title="Briefing du matin"
        subtitle="Digest vocal depuis email, agenda, santé et actus"
        icon={<Gauge size={15} />}
        actions={
          <StatusPill label={enabled ? 'Planifié' : 'Désactivé'} tone={enabled ? 'live' : 'idle'} />
        }
      >
        <div className="flex flex-wrap items-end gap-2">
          <label className="flex flex-1 flex-col gap-1">
            <span className="ap-caption" style={{ color: 'var(--color-text-secondary)' }}>
              Cron
            </span>
            <input
              className="ap-field"
              placeholder={currentCron || '0 7 * * *'}
              value={cron}
              onChange={(e) => setCron(e.target.value)}
            />
          </label>
          <ActionButton
            variant="primary"
            loading={busy}
            onClick={() => void toggle(!enabled)}
          >
            {enabled ? 'Désactiver' : 'Activer'}
          </ActionButton>
          <ActionButton loading={busy} onClick={() => void generate()}>
            Générer maintenant
          </ActionButton>
        </div>
      </Panel>

      <Panel title="Dernier digest" icon={<Gauge size={15} />}>
        {digest.loading ? (
          <Skeleton rows={3} />
        ) : digest.error ? (
          <ErrorNote message={digest.error} onRetry={digest.reload} />
        ) : !digest.data ? (
          <EmptyState title="Aucun digest aujourd'hui" hint="Générez-en un pour le voir apparaître ici." />
        ) : (
          <div className="flex flex-col gap-3">
            <KeyValue
              items={[
                ['Généré le', String(digest.data.generated_at ?? '—')],
                ['Modèle', String(digest.data.model_used ?? '—')],
                ['Voix', String(digest.data.voice_used ?? '—')],
                ['Audio', digest.data.audio_available ? 'disponible' : 'absent'],
                ['Sources', (digest.data.sources_used ?? []).join(', ') || '—'],
              ]}
            />
            <p className="ap-body whitespace-pre-wrap" style={{ color: 'var(--color-text-secondary)' }}>
              {String(digest.data.text ?? '')}
            </p>
          </div>
        )}
      </Panel>

      <Panel title="Historique" icon={<Gauge size={15} />}>
        {history.loading ? (
          <Skeleton rows={2} />
        ) : history.error ? (
          <ErrorNote message={history.error} onRetry={history.reload} />
        ) : (
          <JsonBlock value={history.data ?? []} />
        )}
      </Panel>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Approvals
// ---------------------------------------------------------------------------

export function ApprovalsSection() {
  const approvals = useAsyncData(() => consoleApi.pendingApprovals(), []);
  const [busy, setBusy] = useState<string | null>(null);

  const rows = useMemo(() => asRows<PendingApproval>(approvals.data, 'approvals'), [approvals.data]);

  const decide = async (row: PendingApproval, index: number, approve: boolean) => {
    const id = String(row.action_id ?? row.id ?? index);
    setBusy(id);
    try {
      if (approve) await consoleApi.approveAction(id);
      else await consoleApi.denyAction(id);
      toast.success(approve ? 'Action approuvée' : 'Action refusée');
      await approvals.reload();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Décision impossible');
    } finally {
      setBusy(null);
    }
  };

  return (
    <Panel
      title="Approbations en attente"
      subtitle="Rien ne s'exécute sans votre feu vert"
      icon={<Bell size={15} />}
      actions={
        <StatusPill
          label={`${rows.length} en attente`}
          tone={rows.length > 0 ? 'warn' : 'idle'}
        />
      }
    >
      {approvals.loading ? (
        <Skeleton rows={2} />
      ) : approvals.error ? (
        <ErrorNote message={approvals.error} onRetry={approvals.reload} />
      ) : rows.length === 0 ? (
        <EmptyState title="Rien en attente" hint="Les actions qui exigent une confirmation apparaîtront ici." />
      ) : (
        <ul className="flex flex-col gap-2">
          {rows.map((row, index) => {
            const id = String(row.action_id ?? row.id ?? index);
            return (
              <li
                key={id}
                className="rounded-xl px-3 py-2.5"
                style={{
                  background: 'color-mix(in srgb, var(--color-warning) 7%, transparent)',
                  border: '1px solid color-mix(in srgb, var(--color-warning) 22%, transparent)',
                }}
              >
                <div className="flex flex-wrap items-center gap-3">
                  <AlertTriangle size={15} style={{ color: 'var(--color-warning)' }} />
                  <div className="min-w-0 flex-1">
                    <div className="ap-body truncate">
                      {String(row.tool ?? row.tool_name ?? 'action')}
                    </div>
                    <div className="ap-caption" style={{ color: 'var(--color-text-tertiary)' }}>
                      {id}
                      {row.reason ? ` — ${row.reason}` : ''}
                    </div>
                  </div>
                  <ActionButton
                    variant="primary"
                    loading={busy === id}
                    onClick={() => void decide(row, index, true)}
                  >
                    Approuver
                  </ActionButton>
                  <ConfirmButton
                    confirmLabel="Refuser ?"
                    loading={busy === id}
                    onConfirm={() => void decide(row, index, false)}
                  >
                    Refuser
                  </ConfirmButton>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}

// ---------------------------------------------------------------------------
// Feedback & optimisation
// ---------------------------------------------------------------------------

export function LearningLoopSection() {
  const feedback = useAsyncData(() => consoleApi.feedbackStats(), []);
  const runs = useAsyncData(() => consoleApi.optimizeRuns(), []);
  const [benchmark, setBenchmark] = useState('');
  const [busy, setBusy] = useState(false);

  const start = async () => {
    if (!benchmark.trim()) return;
    setBusy(true);
    try {
      await consoleApi.startOptimizeRun(benchmark.trim());
      toast.success('Optimisation lancée');
      await runs.reload();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Lancement impossible');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <Panel
        title="Boucle d'apprentissage"
        subtitle="Les traces locales nourrissent l'optimisation des compétences"
        icon={<GraduationCap size={15} />}
      >
        <div className="flex flex-wrap items-end gap-2">
          <input
            className="ap-field flex-1"
            placeholder="Benchmark (ex. PinchBench)"
            value={benchmark}
            onChange={(e) => setBenchmark(e.target.value)}
          />
          <ActionButton
            variant="primary"
            loading={busy}
            disabled={!benchmark.trim()}
            onClick={() => void start()}
          >
            Lancer une optimisation
          </ActionButton>
        </div>
      </Panel>

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Retours" icon={<TrendingUp size={15} />}>
          {feedback.loading ? (
            <Skeleton rows={2} />
          ) : feedback.error ? (
            <ErrorNote message={feedback.error} onRetry={feedback.reload} />
          ) : (
            <JsonBlock value={feedback.data ?? {}} />
          )}
        </Panel>
        <Panel title="Runs d'optimisation" icon={<Gauge size={15} />}>
          {runs.loading ? (
            <Skeleton rows={2} />
          ) : runs.error ? (
            <ErrorNote message={runs.error} onRetry={runs.reload} />
          ) : (
            <JsonBlock value={runs.data ?? {}} />
          )}
        </Panel>
      </div>
    </div>
  );
}
