import ProjectLibrary from '../ProjectLibrary';
export default function Page({searchParams}: {searchParams: {new?: string; authorize?: string}}) {
  const platform = searchParams.authorize;
  return <ProjectLibrary initialCreating={searchParams.new === '1'}
    authorizationPlatform={platform && ['github', 'epo_ops', 'douyin', 'bilibili', 'xiaohongshu', 'zhihu', 'x', 'youtube'].includes(platform) ? platform : undefined}/>;
}
