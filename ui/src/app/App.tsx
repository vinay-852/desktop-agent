// The app root: Connect until a token works, then the shell with destinations.
import { useCallback, useEffect, useState } from "react";
import { useMachine } from "@xstate/react";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { Toaster } from "sonner";
import { Shell, type Banner, type Destination } from "./Shell";
import { CommandPalette } from "../components/CommandPalette";
import { ConnectScreen } from "../flows/connect/ConnectScreen";
import { ChatWelcome } from "../screens/ChatWelcome";

// Routes load on demand: the design's budget is for the initial JavaScript, and
// the markdown renderer and charts are the heaviest parts of the app.
const ChatScreen = lazy(() => import("../screens/Chat").then((m) => ({ default: m.ChatScreen })));
const CalendarScreen = lazy(() => import("../screens/Calendar").then((m) => ({ default: m.CalendarScreen })));
const FilesScreen = lazy(() => import("../screens/Files").then((m) => ({ default: m.FilesScreen })));
const JobsScreen = lazy(() => import("../screens/Jobs").then((m) => ({ default: m.JobsScreen })));
const UploadsScreen = lazy(() => import("../screens/Uploads").then((m) => ({ default: m.UploadsScreen })));
const ModelsScreen = lazy(() => import("../screens/Models").then((m) => ({ default: m.ModelsScreen })));
const MonitoringScreen = lazy(() => import("../screens/Monitoring").then((m) => ({ default: m.MonitoringScreen })));
const WorkflowsScreen = lazy(() => import("../screens/Workflows").then((m) => ({ default: m.WorkflowsScreen })));
const EntryPointScreen = lazy(() => import("../screens/EntryPoint").then((m) => ({ default: m.EntryPointScreen })));
const ApprovalsScreen = lazy(() => import("../screens/Approvals").then((m) => ({ default: m.ApprovalsScreen })));
const AuditScreen = lazy(() => import("../screens/Audit").then((m) => ({ default: m.AuditScreen })));
const PrivacyScreen = lazy(() => import("../screens/Privacy").then((m) => ({ default: m.PrivacyScreen })));
const RunsScreen = lazy(() => import("../screens/Runs").then((m) => ({ default: m.RunsScreen })));
const MemoryScreen = lazy(() => import("../screens/Memory").then((m) => ({ default: m.MemoryScreen })));
const KnowledgeScreen = lazy(() => import("../screens/Knowledge").then((m) => ({ default: m.KnowledgeScreen })));
const CostScreen = lazy(() => import("../screens/Cost").then((m) => ({ default: m.CostScreen })));
import { SettingsScreen } from "../screens/Settings";
import { TasksScreen } from "../screens/Tasks";
import { NotesScreen } from "../screens/Notes";

import { Suspense, lazy } from "react";


import { api, profile, request, tokenStore } from "../lib/api";
import type { QueueState } from "../lib/types";
import { connectMachine } from "../flows/connect/machine";
import { dryRunStore, useDryRun } from "./dryrun";
import type { ReadState } from "../lib/state";

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } },
});

const TITLES: Partial<Record<Destination, string>> = {
  chat: "Chat",
  settings: "Settings",
  tasks: "Tasks",
  notes: "Notes",
  calendar: "Calendar",
  files: "Files",
  jobs: "Jobs",
  workflows: "Workflows",
  documents: "Knowledge",
  models: "Models",
  usage: "Usage & cost",
};

function Placeholder({ name }: { name: string }) {
  return (
    <div className="placeholder">
      <p className="state-title">{name}</p>
      <p className="state-hint">This area arrives in a later milestone.</p>
    </div>
  );
}

const DRY_RUN_BANNER = {
  id: "dry-run",
  severity: "purple" as const,
  message: "👁 Dry run is on. Nothing will be changed.",
  action: { label: "Turn off", onClick: () => dryRunStore.set(false) },
};

function AppInner() {
  const [session, send] = useMachine(connectMachine);
  const dryRun = useDryRun();
  const counts = useQuery({
    queryKey: ["nav-counts"],
    queryFn: async () => {
      const [approvals, queue] = await Promise.all([
        request<{ count: number }>("/approvals"),
        request<QueueState>("/queue"),
      ]);
      // Waiting and failed work is what the badge counts.
      return { approvals: approvals.count, jobs: queue.counts.queued + queue.counts.failed + queue.counts.dead };
    },
    refetchInterval: 30_000,
  });

  const costs = useQuery({
    queryKey: ["costs"],
    queryFn: () => request<{ cost_usd: number }>("/costs"),
    refetchInterval: 30_000,
  });
  const [destination, setDestination] = useState<Destination>("chat");
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [banners, setBanners] = useState<Banner[]>([]);
  const [welcome, setWelcome] = useState<ReadState<never[]>>({ status: "loading" });

  const connected = session.matches("connected");

  // One probe on mount when a token is already present. With no token the
  // Connect form is the entry point, which is the "first run" path.
  const hasToken = tokenStore.get() !== null;
  useEffect(() => {
    // Only the first mount probes; after Disconnect there is no token to use.
    if (hasToken) send({ type: "SUBMIT" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // The welcome is an empty state, not a chat: it resolves once the shell is up.
  useEffect(() => {
    if (!connected) {
      setWelcome({ status: "loading" });
      return;
    }
    const timer = setTimeout(() => setWelcome({ status: "empty" }), 150);
    return () => clearTimeout(timer);
  }, [connected]);

  if (!connected) {
    return <ConnectScreen state={session} send={send} />;
  }

  return (
    <Shell
      active={destination}
      onNavigate={setDestination}
      title={TITLES[destination] ?? destination[0]!.toUpperCase() + destination.slice(1)}
      connected={connected}
      costToday={costs.data?.cost_usd}
      counts={{ approvals: counts.data?.approvals, jobs: counts.data?.jobs }}
      onOpenSearch={() => setPaletteOpen(true)}
      profileName={profile.get()}
      onDisconnect={() => {
        // Forget the token and go back to Connect. The session ends here.
        tokenStore.clear();
        queryClient.clear();
        send({ type: "DISCONNECT" });
      }}
      banners={dryRun ? [DRY_RUN_BANNER] : []}
    >
      <Suspense fallback={<div className="placeholder"><p className="state-hint">Loading…</p></div>}>
      {destination === "chat" ? <ChatScreen /> : null}
      {destination === "tasks" ? <TasksScreen /> : null}
      {destination === "notes" ? <NotesScreen /> : null}
      {destination === "calendar" ? <CalendarScreen /> : null}
      {destination === "files" ? <FilesScreen /> : null}
      {destination === "documents" ? <KnowledgeScreen /> : null}
      {destination === "jobs" ? <JobsScreen uploads={<UploadsScreen />} /> : null}
      {destination === "runs" ? <RunsScreen onNavigate={setDestination} /> : null}
      {destination === "workflows" ? <WorkflowsScreen /> : null}
      {destination === "assistants" ? <EntryPointScreen /> : null}
      {destination === "approvals" ? <ApprovalsScreen onNavigate={setDestination} /> : null}
      {destination === "audit" ? <AuditScreen /> : null}
      {destination === "memory" ? <MemoryScreen /> : null}
      {destination === "rules" ? <PrivacyScreen /> : null}
      {destination === "usage" ? <CostScreen /> : null}
      {destination === "models" ? <ModelsScreen /> : null}
      {destination === "settings" ? <SettingsScreen /> : null}
      </Suspense>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        onNavigate={(next) => setDestination(next as Destination)}
      />
    </Shell>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AppInner />
      <Toaster position="bottom-right" duration={5000} />
    </QueryClientProvider>
  );
}
