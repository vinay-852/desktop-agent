// The app root: Connect until a token works, then the shell with destinations.
import { useCallback, useEffect, useState } from "react";
import { useMachine } from "@xstate/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Toaster } from "sonner";
import { Shell, type Banner, type Destination } from "./Shell";
import { ConnectScreen } from "../flows/connect/ConnectScreen";
import { ChatWelcome } from "../screens/ChatWelcome";
import { SettingsScreen } from "../screens/Settings";
import { TasksScreen } from "../screens/Tasks";
import { NotesScreen } from "../screens/Notes";
import { CalendarScreen } from "../screens/Calendar";
import { FilesScreen } from "../screens/Files";
import { ChatScreen } from "../screens/Chat";
import { JobsScreen } from "../screens/Jobs";
import { UploadsScreen } from "../screens/Uploads";
import { api, tokenStore } from "../lib/api";
import { connectMachine } from "../flows/connect/machine";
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
  documents: "Uploads",
};

function Placeholder({ name }: { name: string }) {
  return (
    <div className="placeholder">
      <p className="state-title">{name}</p>
      <p className="state-hint">This area arrives in a later milestone.</p>
    </div>
  );
}

function AppInner() {
  const [session, send] = useMachine(connectMachine);
  const [destination, setDestination] = useState<Destination>("chat");
  const [banners, setBanners] = useState<Banner[]>([]);
  const [welcome, setWelcome] = useState<ReadState<never[]>>({ status: "loading" });

  const connected = session.matches("connected");

  // One probe on mount when a token is already present. With no token the
  // Connect form is the entry point, which is the "first run" path.
  const hasToken = tokenStore.get() !== null;
  useEffect(() => {
    if (hasToken) send({ type: "SUBMIT" });
  }, [hasToken, send]);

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
      banners={[]}
    >
      {destination === "chat" ? <ChatScreen /> : null}
      {destination === "settings" ? <SettingsScreen /> : null}
      {destination === "tasks" ? <TasksScreen /> : null}
      {destination === "notes" ? <NotesScreen /> : null}
      {destination === "calendar" ? <CalendarScreen /> : null}
      {destination === "files" ? <FilesScreen /> : null}
      {destination === "jobs" ? <JobsScreen /> : null}
      {destination === "documents" ? <UploadsScreen /> : null}
      {!["chat", "settings", "tasks", "notes", "calendar", "files", "jobs", "documents"].includes(destination) ? (
        <Placeholder name={TITLES[destination] ?? destination} />
      ) : null}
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
