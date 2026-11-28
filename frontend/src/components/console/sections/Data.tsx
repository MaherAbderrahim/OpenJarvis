import { useMemo, useState } from 'react';
import { toast } from 'sonner';
import {
  BookOpen,
  Database,
  FolderSync,
  MessageCircle,
  Plug,
  RefreshCw,
  Search,
  Unplug,
} from 'lucide-react';
import { consoleApi, type ChannelRow, type ConnectorRow, type SessionRow, type SkillRow } from '../../../lib/console-api';
import {
  ActionButton,
  ConfirmButton,
  EmptyState,
  ErrorNote,
  JsonBlock,
  Panel,
  Sheet,
  Skeleton,
  StatTile,
  StatusPill,
  asRows,
  useAsyncData,
} from '../ConsoleKit';

// ---------------------------------------------------------------------------
// Connectors
// ---------------------------------------------------------------------------

export function ConnectorsSection() {
  const connectors = useAsyncData(() => consoleApi.connectors(), []);
  const [selected, setSelected] = useState<ConnectorRow | null>(null);
  const [pathValue, setPathValue] = useState('');
  const [tokenValue, setTokenValue] = useState('');
  const [busy, setBusy] = useState<string | null>(null);

  // The list payload has no auth_url — only the per-connector detail does.
  const detailState = useAsyncData(
    () =>
      selected
        ? consoleApi
            .connector(String(selected.connector_id ?? selected.id ?? ''))
            .catch(() => null)
        : Promise.resolve(null),
    [selected ? String(selected.connector_id ?? selected.id ?? '') : ''],
  );

  const rows = useMemo(() => asRows<ConnectorRow>(connectors.data, 'connectors'), [connectors.data]);

  const idOf = (row: ConnectorRow, index: number) => String(row.connector_id ?? row.id ?? index);
  const authType = (row: ConnectorRow) => String(row.auth_type ?? 'unknown');
  const authUrl =
    (detailState.data as ConnectorRow | null)?.auth_url ??
    (selected?.auth_url as string | undefined);

  const connect = async () => {
    if (!selected) return;
    const id = idOf(selected, 0);
    setBusy('connect');
    try {
      const payload: Record<string, unknown> = {};
      if (pathValue.trim()) payload.path = pathValue.trim();
      if (tokenValue.trim()) payload.token = tokenValue.trim();
      await consoleApi.connectConnector(id, payload);
      toast.success(`${id} connecté`);
      setSelected(null);
      setPathValue('');
      setTokenValue('');
      await connectors.reload();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Connexion impossible');
    } finally {
      setBusy(null);
    }
  };

  const disconnect = async (row: ConnectorRow, index: number) => {
    const id = idOf(row, index);
    setBusy(id);
    try {
      await consoleApi.disconnectConnector(id);
      toast.success(`${id} déconnecté`);
      await connectors.reload();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Déconnexion impossible');
    } finally {
      setBusy(null);
    }
  };

  const sync = async (row: ConnectorRow, index: number) => {
    const id = idOf(row, index);
    setBusy(`sync:${id}`);
    try {
      await consoleApi.syncConnector(id);
      toast.success(`Synchronisation de ${id} lancée`);
      await connectors.reload();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Synchronisation impossible');
    } finally {
      setBusy(null);
    }
  };

  const connectedCount = rows.filter((r) => r.connected).length;

  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile label="Connecteurs" value={rows.length} />
        <StatTile label="Connectés" value={connectedCount} tone="success" />
        <StatTile
          label="OAuth"
          value={rows.filter((r) => authType(r) === 'oauth').length}
          tone="accent"
        />
        <StatTile
          label="Fichiers"
          value={rows.filter((r) => authType(r) === 'filesystem').length}
        />
      </div>

      <Panel title="Sources de données" subtitle="Gmail, Google Drive, Notion, Obsidian…" icon={<Plug size={15} />}>
        {connectors.loading ? (
          <Skeleton rows={4} />
        ) : connectors.error ? (
          <ErrorNote message={connectors.error} onRetry={connectors.reload} />
        ) : rows.length === 0 ? (
          <EmptyState title="Aucun connecteur" hint="Les connecteurs installés sur le runtime apparaissent ici." />
        ) : (
          <ul className="flex flex-col gap-2">
            {rows.map((row, index) => {
              const id = idOf(row, index);
              return (
                <li
                  key={id}
                  className="flex flex-wrap items-center gap-3 rounded-xl px-3 py-2.5"
                  style={{
                    background: 'color-mix(in srgb, var(--color-surface) 50%, transparent)',
                    border: '1px solid var(--ap-edge-light)',
                  }}
                >
                  <div className="min-w-0 flex-1">
                    <div className="ap-body truncate">
                      {String(row.display_name ?? row.name ?? id)}
                    </div>
                    <div className="ap-caption" style={{ color: 'var(--color-text-tertiary)' }}>
                      {id} · {authType(row)}
                    </div>
                  </div>
                  <StatusPill
                    label={row.connected ? 'Connecté' : 'Déconnecté'}
                    tone={row.connected ? 'live' : 'idle'}
                  />
                  <ActionButton
                    icon={<RefreshCw size={13} />}
                    loading={busy === `sync:${id}`}
                    onClick={() => void sync(row, index)}
                  >
                    Synchroniser
                  </ActionButton>
                  {row.connected ? (
                    <ConfirmButton
                      icon={<Unplug size={13} />}
                      confirmLabel="Déconnecter ?"
                      loading={busy === id}
                      onConfirm={() => void disconnect(row, index)}
                    >
                      Déconnecter
                    </ConfirmButton>
                  ) : (
                    <ActionButton
                      onClick={() => {
                        setSelected(row);
                        setPathValue('');
                        setTokenValue('');
                      }}
                    >
                      Connecter
                    </ActionButton>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </Panel>

      <Sheet
        open={selected !== null}
        onClose={() => setSelected(null)}
        title={String(selected?.display_name ?? selected?.name ?? 'Connecteur')}
        subtitle={selected ? `${idOf(selected, 0)} · ${authType(selected)}` : undefined}
      >
        <div className="flex flex-col gap-4">
          {authType(selected ?? {}) === 'oauth' ? (
            <div className="flex flex-col gap-3">
              <p className="ap-body" style={{ color: 'var(--color-text-secondary)' }}>
                Ce connecteur utilise OAuth. Ouvrez la page d'autorisation, puis collez le code
                d'autorisation.
              </p>
              {authUrl ? (
                <ActionButton
                  variant="primary"
                  onClick={() => window.open(String(authUrl), '_blank', 'noopener')}
                >
                  Ouvrir la page d'autorisation
                </ActionButton>
              ) : null}
              <input
                className="ap-field"
                placeholder="Code d'autorisation"
                value={tokenValue}
                onChange={(e) => setTokenValue(e.target.value)}
              />
            </div>
          ) : authType(selected ?? {}) === 'filesystem' ? (
            <div className="flex flex-col gap-3">
              <p className="ap-body" style={{ color: 'var(--color-text-secondary)' }}>
                Indiquez le dossier (ou le chemin) que ce connecteur doit indexer.
              </p>
              <input
                className="ap-field"
                placeholder="C:\Users\maher\Documents"
                value={pathValue}
                onChange={(e) => setPathValue(e.target.value)}
              />
            </div>
          ) : (
            <p className="ap-body" style={{ color: 'var(--color-text-secondary)' }}>
              Ce connecteur s'authentifie localement : aucune information à saisir.
            </p>
          )}
          <ActionButton variant="primary" loading={busy === 'connect'} onClick={() => void connect()}>
            Connecter
          </ActionButton>
        </div>
      </Sheet>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Channels
// ---------------------------------------------------------------------------

export function ChannelsSection() {
  const channels = useAsyncData(() => consoleApi.channels(), []);
  const status = useAsyncData(() => consoleApi.channelStatus(), []);
  const [channel, setChannel] = useState('');
  const [content, setContent] = useState('');
  const [busy, setBusy] = useState(false);

  const rows = useMemo(() => asRows<ChannelRow>(channels.data, 'channels'), [channels.data]);

  const send = async () => {
    if (!channel.trim() || !content.trim()) return;
    setBusy(true);
    try {
      await consoleApi.sendChannelMessage(channel.trim(), content.trim());
      toast.success('Message envoyé');
      setContent('');
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Envoi impossible');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <Panel
        title="Canaux"
        subtitle="Telegram, Slack, Discord, WhatsApp…"
        icon={<MessageCircle size={15} />}
        actions={
          <StatusPill
            label={String(channels.data?.status ?? 'inactif')}
            tone={channels.data?.status === 'running' ? 'live' : 'idle'}
          />
        }
      >
        {channels.loading ? (
          <Skeleton rows={3} />
        ) : channels.error ? (
          <ErrorNote message={channels.error} onRetry={channels.reload} />
        ) : rows.length === 0 ? (
          <EmptyState
            title="Aucun canal configuré"
            hint="Le pont de canaux doit être activé pour pouvoir envoyer des messages."
          />
        ) : (
          <ul className="flex flex-col gap-1.5">
            {rows.map((row, index) => (
              <li
                key={String(row.name ?? row.id ?? index)}
                className="flex items-center gap-3 rounded-xl px-3 py-2"
                style={{
                  background: 'color-mix(in srgb, var(--color-surface) 50%, transparent)',
                  border: '1px solid var(--ap-edge-light)',
                }}
              >
                <span className="ap-body flex-1 truncate">{String(row.name ?? row.id ?? index)}</span>
                <StatusPill
                  label={String(row.status ?? 'inactif')}
                  tone={row.status === 'running' || row.connected ? 'live' : 'idle'}
                />
              </li>
            ))}
          </ul>
        )}
      </Panel>

      <Panel title="Envoyer un message" icon={<MessageCircle size={15} />}>
        <div className="flex flex-col gap-2">
          <input
            className="ap-field"
            placeholder="Canal (ex. telegram)"
            value={channel}
            onChange={(e) => setChannel(e.target.value)}
          />
          <textarea
            className="ap-field min-h-[80px] resize-y"
            placeholder="Votre message…"
            value={content}
            onChange={(e) => setContent(e.target.value)}
          />
          <div>
            <ActionButton
              variant="primary"
              loading={busy}
              disabled={!channel.trim() || !content.trim()}
              onClick={() => void send()}
            >
              Envoyer
            </ActionButton>
          </div>
        </div>
      </Panel>

      <Panel title="État du pont" icon={<FolderSync size={15} />}>
        {status.loading ? (
          <Skeleton rows={2} />
        ) : status.error ? (
          <ErrorNote message={status.error} onRetry={status.reload} />
        ) : (
          <JsonBlock value={status.data ?? {}} />
        )}
      </Panel>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Memory
// ---------------------------------------------------------------------------

export function MemorySection() {
  const stats = useAsyncData(() => consoleApi.memoryStats(), []);
  const config = useAsyncData(() => consoleApi.memoryConfig(), []);
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<unknown[]>([]);
  const [searching, setSearching] = useState(false);
  const [content, setContent] = useState('');
  const [indexPath, setIndexPath] = useState('');

  const search = async () => {
    if (!query.trim()) return;
    setSearching(true);
    try {
      const payload = await consoleApi.memorySearch(query.trim());
      setResults(Array.isArray(payload?.results) ? payload.results : []);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Recherche impossible');
    } finally {
      setSearching(false);
    }
  };

  const store = async () => {
    if (!content.trim()) return;
    try {
      await consoleApi.memoryStore(content.trim());
      toast.success('Mémoire enregistrée');
      setContent('');
      await stats.reload();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Enregistrement impossible');
    }
  };

  const index = async () => {
    if (!indexPath.trim()) return;
    try {
      const res = await consoleApi.memoryIndex(indexPath.trim());
      toast.success(`Indexation terminée : ${JSON.stringify(res)}`);
      await stats.reload();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Indexation impossible');
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile
          label="Entrées"
          value={String(stats.data?.entries ?? 0)}
          tone="accent"
          hint={String(stats.data?.backend ?? 'aucun')}
        />
        <StatTile label="Requêtes" value={String(results.length)} hint="résultats affichés" />
        <StatTile
          label="Indexer un dossier"
          value={config.loading ? '…' : String((config.data as Record<string, unknown>)?.enabled ?? '—')}
        />
        <StatTile label="Statut" value={String(stats.data?.status ?? 'inconnu')} />
      </div>

      <Panel title="Rechercher" icon={<Search size={15} />}>
        <div className="flex gap-2">
          <input
            className="ap-field flex-1"
            placeholder="Que dois-je me rappeler ?"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') void search();
            }}
          />
          <ActionButton variant="primary" loading={searching} onClick={() => void search()}>
            Rechercher
          </ActionButton>
        </div>
        {results.length > 0 && (
          <ul className="mt-3 flex flex-col gap-1.5">
            {results.map((hit, index) => {
              const row = hit as Record<string, unknown>;
              return (
                <li
                  key={index}
                  className="rounded-xl px-3 py-2"
                  style={{
                    background: 'color-mix(in srgb, var(--color-surface) 50%, transparent)',
                    border: '1px solid var(--ap-edge-light)',
                  }}
                >
                  <div className="ap-body">{String(row.content ?? row.text ?? '')}</div>
                  {row.score !== undefined && (
                    <div className="ap-caption ap-numeric" style={{ color: 'var(--color-text-tertiary)' }}>
                      score {Number(row.score).toFixed(3)}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </Panel>

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Mémoriser" icon={<Database size={15} />}>
          <textarea
            className="ap-field min-h-[90px] resize-y"
            placeholder="Un fait utile à retenir…"
            value={content}
            onChange={(e) => setContent(e.target.value)}
          />
          <div className="mt-2">
            <ActionButton variant="primary" disabled={!content.trim()} onClick={() => void store()}>
              Enregistrer
            </ActionButton>
          </div>
        </Panel>

        <Panel title="Indexer un dossier" icon={<FolderSync size={15} />}>
          <input
            className="ap-field w-full"
            placeholder="C:\Users\maher\Notes"
            value={indexPath}
            onChange={(e) => setIndexPath(e.target.value)}
          />
          <div className="mt-2">
            <ActionButton disabled={!indexPath.trim()} onClick={() => void index()}>
              Indexer
            </ActionButton>
          </div>
        </Panel>
      </div>

      <Panel title="Configuration mémoire" icon={<Database size={15} />}>
        {config.loading ? (
          <Skeleton rows={2} />
        ) : config.error ? (
          <ErrorNote message={config.error} onRetry={config.reload} />
        ) : (
          <JsonBlock value={config.data ?? {}} />
        )}
      </Panel>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Skills
// ---------------------------------------------------------------------------

export function SkillsSection() {
  const skills = useAsyncData(() => consoleApi.skills(), []);
  const rows = useMemo(() => asRows<SkillRow>(skills.data, 'skills'), [skills.data]);

  return (
    <Panel
      title="Compétences"
      subtitle="Chaque compétence est un outil que les agents découvrent à la demande"
      icon={<BookOpen size={15} />}
    >
      {skills.loading ? (
        <Skeleton rows={3} />
      ) : skills.error ? (
        <ErrorNote message={skills.error} onRetry={skills.reload} />
      ) : rows.length === 0 ? (
        <EmptyState
          title="Aucune compétence installée"
          hint="Importez depuis Hermes, OpenClaw ou n'importe quel dépôt GitHub avec `jarvis skill install`."
        />
      ) : (
        <ul className="flex flex-wrap gap-2">
          {rows.map((skill, index) => (
            <li
              key={String(skill.name ?? index)}
              className="ap-caption rounded-full px-3 py-1.5"
              style={{
                background: 'color-mix(in srgb, var(--color-surface) 58%, transparent)',
                border: '1px solid var(--ap-edge-light)',
                color: 'var(--color-text)',
              }}
            >
              {String(skill.name ?? index)}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

// ---------------------------------------------------------------------------
// Sessions
// ---------------------------------------------------------------------------

export function SessionsSection() {
  const sessions = useAsyncData(() => consoleApi.sessions(30), []);
  const [open, setOpen] = useState<string | null>(null);
  const detail = useAsyncData(
    () => (open ? consoleApi.session(open) : Promise.resolve(null)),
    [open],
  );

  const rows = useMemo(() => asRows<SessionRow>(sessions.data, 'sessions'), [sessions.data]);

  return (
    <div className="flex flex-col gap-4">
      <Panel title="Sessions récentes" icon={<Database size={15} />}>
        {sessions.loading ? (
          <Skeleton rows={4} />
        ) : sessions.error ? (
          <ErrorNote message={sessions.error} onRetry={sessions.reload} />
        ) : rows.length === 0 ? (
          <EmptyState title="Aucune session" hint="Les sessions de conversation apparaîtront ici." />
        ) : (
          <ul className="flex flex-col gap-1.5">
            {rows.map((row, index) => {
              const id = String(row.id ?? row.session_id ?? index);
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
                    {String(row.agent ?? '')}
                  </span>
                  <ActionButton onClick={() => setOpen(id)}>Ouvrir</ActionButton>
                </li>
              );
            })}
          </ul>
        )}
      </Panel>

      <Sheet
        open={open !== null}
        onClose={() => setOpen(null)}
        title="Session"
        subtitle={open ?? undefined}
      >
        {detail.loading ? (
          <Skeleton rows={4} />
        ) : detail.error ? (
          <ErrorNote message={detail.error} onRetry={detail.reload} />
        ) : (
          <JsonBlock value={detail.data ?? {}} />
        )}
      </Sheet>
    </div>
  );
}
