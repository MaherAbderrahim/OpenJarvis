import { useMemo, useState } from 'react';
import { toast } from 'sonner';
import {
  Bot,
  Cpu,
  Download,
  Gauge,
  HardDrive,
  MessageSquare,
  Plus,
  Power,
  Trash2,
  Zap,
} from 'lucide-react';
import { consoleApi, type AgentRow, type ModelRow } from '../../../lib/console-api';
import {
  ActionButton,
  ConfirmButton,
  EmptyState,
  ErrorNote,
  JsonBlock,
  KeyValue,
  Panel,
  Skeleton,
  StatTile,
  StatusPill,
  asRows,
  useAsyncData,
} from '../ConsoleKit';

// ---------------------------------------------------------------------------
// Overview
// ---------------------------------------------------------------------------

export function OverviewSection() {
  const health = useAsyncData(() => consoleApi.health(), []);
  const info = useAsyncData(() => consoleApi.serverInfo(), []);
  const savings = useAsyncData(() => consoleApi.savings(), []);
  const telemetry = useAsyncData(() => consoleApi.telemetryStats(), []);
  const energy = useAsyncData(() => consoleApi.energy(), []);
  const models = useAsyncData(() => consoleApi.models(), []);

  const modelRows = useMemo(() => asRows<ModelRow>(models.data, 'data'), [models.data]);
  const infoData = info.data ?? {};
  const savingsData = savings.data ?? {};
  const telemetryData = telemetry.data ?? {};
  const energyData = energy.data ?? {};

  const energyWh = Number(energyData.total_energy_j ?? 0) / 3600;
  const providers = Array.isArray(savingsData.per_provider) ? savingsData.per_provider : [];

  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile
          label="Moteur"
          value={String(infoData.engine ?? '—')}
          tone="accent"
          hint={String(infoData.model ?? 'no model selected')}
        />
        <StatTile
          label="Appels locaux"
          value={String(savingsData.total_calls ?? 0)}
          hint={`${savingsData.total_tokens ?? 0} tokens`}
        />
        <StatTile
          label="Énergie"
          value={energyWh >= 1000 ? (energyWh / 1000).toFixed(2) : energyWh.toFixed(1)}
          unit={energyWh >= 1000 ? 'kWh' : 'Wh'}
          tone="success"
          hint={`${Number(energyData.avg_power_w ?? 0).toFixed(0)} W moyen`}
        />
        <StatTile
          label="Débit"
          value={Number(telemetryData.avg_throughput_tok_per_sec ?? 0).toFixed(1)}
          unit="tok/s"
          tone={Number(telemetryData.avg_throughput_tok_per_sec ?? 0) > 0 ? 'success' : 'default'}
          hint={`${Number(telemetryData.total_requests ?? 0)} requête(s)`}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel
          title="Système"
          icon={<Gauge size={15} />}
          actions={
            <StatusPill
              label={health.error ? 'Hors ligne' : health.loading ? 'Vérification' : 'En ligne'}
              tone={health.error ? 'error' : health.loading ? 'idle' : 'live'}
            />
          }
        >
          {info.loading ? (
            <Skeleton rows={4} />
          ) : info.error ? (
            <ErrorNote message={info.error} onRetry={info.reload} />
          ) : (
            <KeyValue
              items={[
                ['Modèle', String(infoData.model ?? '—')],
                ['Moteur', String(infoData.engine ?? '—')],
                ['Agent', String(infoData.agent ?? 'simple')],
                ...Object.entries(infoData)
                  .filter(
                    ([key, value]) =>
                      !['model', 'engine', 'agent'].includes(key) && typeof value !== 'object',
                  )
                  .map(([key, value]): [string, string] => [key, String(value)]),
              ]}
            />
          )}
        </Panel>

        <Panel
          title="Économie"
          subtitle="Ce que le local-first vous fait économiser"
          icon={<Zap size={15} />}
        >
          {savings.loading ? (
            <Skeleton rows={3} />
          ) : savings.error ? (
            <ErrorNote message={savings.error} onRetry={savings.reload} />
          ) : (
            <div className="flex flex-col gap-3">
              <div className="grid grid-cols-2 gap-3">
                <StatTile label="Coût local" value={`$${Number(savingsData.local_cost ?? 0).toFixed(4)}`} tone="success" />
                <StatTile label="Tokens" value={Number(savingsData.total_tokens ?? 0).toLocaleString()} />
              </div>
              {providers.length === 0 ? (
                <EmptyState
                  title="Aucun fournisseur cloud actif"
                  hint="Les comparaisons apparaîtront dès qu'un routage cloud sera actif."
                />
              ) : (
                <ul className="flex flex-col gap-1.5">
                  {providers.map((provider, index) => (
                    <li
                      key={String(provider.provider ?? index)}
                      className="flex items-center gap-3 rounded-xl px-3 py-2"
                      style={{
                        background: 'color-mix(in srgb, var(--color-surface) 50%, transparent)',
                        border: '1px solid var(--ap-edge-light)',
                      }}
                    >
                      <span className="ap-body flex-1 truncate">
                        {String(provider.label ?? provider.provider ?? 'provider')}
                      </span>
                      <span className="ap-caption ap-numeric" style={{ color: 'var(--color-text-secondary)' }}>
                        {Number(provider.total_cost ?? 0).toFixed(4)} $
                      </span>
                      <span className="ap-caption ap-numeric" style={{ color: 'var(--color-text-tertiary)' }}>
                        {Number(provider.energy_wh ?? 0).toFixed(1)} Wh
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </Panel>
      </div>

      <Panel
        title="Modèles disponibles"
        subtitle={`${modelRows.length} modèle(s) exposé(s) par le moteur`}
        icon={<Cpu size={15} />}
      >
        {models.loading ? (
          <Skeleton rows={2} />
        ) : models.error ? (
          <ErrorNote message={models.error} onRetry={models.reload} />
        ) : modelRows.length === 0 ? (
          <EmptyState title="Aucun modèle" hint="Tirez un modèle depuis l'onglet Modèles." />
        ) : (
          <div className="flex flex-wrap gap-2">
            {modelRows.map((model) => (
              <span
                key={String(model.id)}
                className="ap-caption rounded-full px-3 py-1.5"
                style={{
                  background: 'color-mix(in srgb, var(--color-surface) 58%, transparent)',
                  border: '1px solid var(--ap-edge-light)',
                  color: 'var(--color-text)',
                }}
              >
                {String(model.id)}
              </span>
            ))}
          </div>
        )}
      </Panel>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Models
// ---------------------------------------------------------------------------

export function ModelsSection() {
  const models = useAsyncData(() => consoleApi.models(), []);
  const recommended = useAsyncData(() => consoleApi.recommendedModel(), []);
  const [pullName, setPullName] = useState('');
  const [busy, setBusy] = useState<string | null>(null);

  const rows = useMemo(() => asRows<ModelRow>(models.data, 'data'), [models.data]);

  const pull = async () => {
    const name = pullName.trim();
    if (!name) return;
    setBusy('pull');
    try {
      await consoleApi.pullModel(name);
      toast.success(`Téléchargement de ${name} lancé`);
      setPullName('');
      await models.reload();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Échec du téléchargement');
    } finally {
      setBusy(null);
    }
  };

  const remove = async (id: string) => {
    setBusy(id);
    try {
      await consoleApi.deleteModel(id);
      toast.success(`${id} supprimé`);
      await models.reload();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Suppression impossible');
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <Panel
        title="Télécharger un modèle"
        subtitle={
          recommended.data?.model
            ? `Recommandé pour cette machine : ${recommended.data.model}${
                recommended.data.reason ? ` — ${recommended.data.reason}` : ''
              }`
            : 'Le modèle recommandé est calculé à partir de votre matériel.'
        }
        icon={<Download size={15} />}
      >
        <div className="flex flex-wrap items-center gap-2">
          <input
            className="ap-field min-w-[220px] flex-1"
            placeholder="qwen3.5:9b-q8_0"
            value={pullName}
            onChange={(e) => setPullName(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') void pull();
            }}
          />
          <ActionButton variant="primary" loading={busy === 'pull'} onClick={() => void pull()}>
            Télécharger
          </ActionButton>
          {recommended.data?.model && (
            <ActionButton onClick={() => setPullName(recommended.data?.model ?? '')}>
              Utiliser la recommandation
            </ActionButton>
          )}
        </div>
      </Panel>

      <Panel title="Modèles installés" icon={<HardDrive size={15} />}>
        {models.loading ? (
          <Skeleton rows={3} />
        ) : models.error ? (
          <ErrorNote message={models.error} onRetry={models.reload} />
        ) : rows.length === 0 ? (
          <EmptyState title="Aucun modèle installé" hint="Les modèles téléchargés apparaissent ici." />
        ) : (
          <ul className="flex flex-col gap-1.5">
            {rows.map((model) => (
              <li
                key={String(model.id)}
                className="flex items-center gap-3 rounded-xl px-3 py-2.5"
                style={{
                  background: 'color-mix(in srgb, var(--color-surface) 50%, transparent)',
                  border: '1px solid var(--ap-edge-light)',
                }}
              >
                <div className="min-w-0 flex-1">
                  <div className="ap-body truncate">{String(model.id)}</div>
                  <div className="ap-caption" style={{ color: 'var(--color-text-tertiary)' }}>
                    {String(model.owned_by ?? 'local')}
                  </div>
                </div>
                {/* Only locally-owned models can be removed — cloud and
                    third-party engines own their own catalogue. */}
                {model.owned_by === 'openjarvis' ? (
                  <ConfirmButton
                    icon={<Trash2 size={13} />}
                    confirmLabel="Supprimer ?"
                    loading={busy === model.id}
                    onConfirm={() => void remove(String(model.id))}
                  >
                    Supprimer
                  </ConfirmButton>
                ) : (
                  <span className="ap-caption" style={{ color: 'var(--color-text-tertiary)' }}>
                    distant
                  </span>
                )}
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Agents
// ---------------------------------------------------------------------------

interface RegisteredAgent {
  key?: string;
  class?: string;
  accepts_tools?: boolean;
}

export function AgentsSection() {
  const agents = useAsyncData(() => consoleApi.agents(), []);
  const [agentType, setAgentType] = useState('');
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState('');

  const registered = useMemo(
    () => (agents.data?.registered ?? []) as RegisteredAgent[],
    [agents.data],
  );
  const running = useMemo(() => agents.data?.running ?? [], [agents.data]);

  const spawn = async () => {
    if (!agentType) return;
    setBusy('spawn');
    try {
      await consoleApi.spawnAgent(agentType);
      toast.success(`Agent ${agentType} démarré`);
      await agents.reload();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Démarrage impossible');
    } finally {
      setBusy(null);
    }
  };

  const kill = async (id: string) => {
    setBusy(id);
    try {
      await consoleApi.killAgent(id);
      toast.success(`Agent ${id} arrêté`);
      await agents.reload();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Arrêt impossible');
    } finally {
      setBusy(null);
    }
  };

  const send = async (id: string) => {
    const text = message.trim();
    if (!text) return;
    setBusy(`msg:${id}`);
    try {
      await consoleApi.messageAgent(id, text);
      toast.success('Message envoyé');
      setMessage('');
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Envoi impossible');
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <Panel
        title="Agents disponibles"
        subtitle="Les huit agents intégrés au runtime"
        icon={<Bot size={15} />}
      >
        {agents.loading ? (
          <Skeleton rows={3} />
        ) : agents.error ? (
          <ErrorNote message={agents.error} onRetry={agents.reload} />
        ) : (
          <div className="flex flex-col gap-3">
            <div className="flex flex-wrap gap-2">
              {registered.map((agent) => (
                <button
                  key={String(agent.key)}
                  type="button"
                  onClick={() => setAgentType(String(agent.key))}
                  className="ap-control ap-press-subtle ap-press"
                  style={
                    agentType === agent.key
                      ? {
                          borderColor: 'color-mix(in srgb, var(--color-accent) 50%, transparent)',
                          color: 'var(--color-accent)',
                        }
                      : undefined
                  }
                >
                  {String(agent.key)}
                </button>
              ))}
            </div>
            <div className="flex items-center gap-2">
              <ActionButton
                variant="primary"
                icon={<Plus size={13} />}
                loading={busy === 'spawn'}
                disabled={!agentType}
                onClick={() => void spawn()}
              >
                Démarrer {agentType || 'un agent'}
              </ActionButton>
              {agentType && (
                <span className="ap-caption" style={{ color: 'var(--color-text-tertiary)' }}>
                  {registered.find((a) => a.key === agentType)?.class ?? ''}
                </span>
              )}
            </div>
          </div>
        )}
      </Panel>

      <Panel title="Agents en cours" icon={<Power size={15} />}>
        {agents.loading ? (
          <Skeleton rows={2} />
        ) : running.length === 0 ? (
          <EmptyState title="Aucun agent actif" hint="Démarrez-en un ci-dessus pour le piloter." />
        ) : (
          <ul className="flex flex-col gap-2">
            {running.map((agent: AgentRow, index) => {
              const id = String(agent.id ?? agent.agent_id ?? index);
              return (
                <li
                  key={id}
                  className="rounded-xl px-3 py-2.5"
                  style={{
                    background: 'color-mix(in srgb, var(--color-surface) 50%, transparent)',
                    border: '1px solid var(--ap-edge-light)',
                  }}
                >
                  <div className="flex items-center gap-3">
                    <div className="min-w-0 flex-1">
                      <div className="ap-body truncate">{id}</div>
                      <div className="ap-caption" style={{ color: 'var(--color-text-tertiary)' }}>
                        {String(agent.agent_type ?? agent.state ?? 'agent')}
                      </div>
                    </div>
                    <StatusPill
                      label={String(agent.status ?? 'running')}
                      tone={agent.status === 'error' ? 'error' : 'live'}
                    />
                    <ConfirmButton
                      icon={<Power size={13} />}
                      confirmLabel="Arrêter ?"
                      loading={busy === id}
                      onConfirm={() => void kill(id)}
                    >
                      Arrêter
                    </ConfirmButton>
                  </div>
                  <div className="mt-2.5 flex gap-2">
                    <input
                      className="ap-field flex-1"
                      placeholder="Envoyer une instruction…"
                      value={message}
                      onChange={(e) => setMessage(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') void send(id);
                      }}
                    />
                    <ActionButton
                      icon={<MessageSquare size={13} />}
                      loading={busy === `msg:${id}`}
                      onClick={() => void send(id)}
                    >
                      Envoyer
                    </ActionButton>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </Panel>

      <Panel title="Brut" icon={<JsonBlockIcon />} subtitle="Charge utile complète de /v1/agents">
        <JsonBlock value={agents.data ?? {}} />
      </Panel>
    </div>
  );
}

function JsonBlockIcon() {
  return <span className="ap-micro">{'{}'}</span>;
}
