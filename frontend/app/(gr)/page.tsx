import {redirect} from 'next/navigation';
import HomeScreen from './_components/HomeScreen';

export default function Page({searchParams}: {searchParams: {draft_id?: string; task_id?: string}}) {
  // Keep existing bookmarked legacy task/draft links working.
  if (searchParams.draft_id || searchParams.task_id) return <HomeScreen />;
  redirect('/native/projects');
}
