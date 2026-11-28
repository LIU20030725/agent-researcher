import type { Metadata, Viewport } from 'next';
import '@fontsource/gelasio/400.css';
import '@fontsource/gelasio/500.css';
import '@fontsource/gelasio/600.css';
import '@fontsource-variable/instrument-sans';
import '@fontsource-variable/jetbrains-mono';
import { SettingsDialog } from './_components/Settings';
import { TopBar } from './_components/ui';
import ResearchRelay from './_components/ResearchRelay';
import './gr.css';

export const metadata: Metadata = {
  title: 'Agent Researcher',
};

export const viewport: Viewport = {
  themeColor: '#EEE7D8',
};

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className={`gr gr-local-fonts min-h-screen w-full bg-paper font-body text-ink`}>
      <div className="gr-grain" aria-hidden="true" />
      <ResearchRelay />
      <TopBar />
      {children}
      <SettingsDialog />
    </div>
  );
}
