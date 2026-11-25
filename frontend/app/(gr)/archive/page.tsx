import type { Metadata } from 'next';
import ArchiveScreen from '../_components/ArchiveScreen';

export const metadata: Metadata = { title: "研究归档 · Agent Researcher" };

export default function Page() {
  return <ArchiveScreen />;
}
