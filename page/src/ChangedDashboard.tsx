/** The dashboards that a change reaches: each tile that has changed, before and now. */
import { dashboardFile, useChangedDashboard, type Changes, type ChangedTile, type DrawnTile, type Labels, type Since } from './api'
import { Drawing } from './Explore'
import { Loading, Problems, Segment, Whole, Words } from './parts'
import { go, link, withParam } from './place'
import { useWorkspace } from './workspace'

export function ChangedDashboards({ dashboards, since }: { dashboards: Changes['dashboards']; since: Since }) {
  const { place, project } = useWorkspace()
  const name = dashboards.find((one) => one === place.params.get('dashboard')) ?? dashboards[0]
  if (name === undefined) return null
  return (
    <section aria-label="What it shows" className="changed">
      <h2>What it shows</h2>
      {dashboards.length > 1 && (
        <Segment of={dashboards.map((one) => [one, project.dashboards[one] ?? one] as const)} on={name} pick={(one) => go(link('review', '', withParam(place.params, 'dashboard', [one])))} name="Dashboard" />
      )}
      <ChangedDashboard key={name} name={name} since={since} />
    </section>
  )
}

function ChangedDashboard({ name, since }: { name: string; since: Since }) {
  const { project, cases, ticked } = useWorkspace()
  const { data, error } = useChangedDashboard(since, name, project.compared, cases)
  if (error || !data) return <Loading error={error}>Drawing it as it was and as it is…</Loading>
  const { tiles, same, moved } = data
  const here = name in project.dashboards
  return (
    <>
      <div className="head">
        <h3>
          {data.title} <small>{here ? <Keys keys={data.keys} /> : 'removed'}</small>
        </h3>
        {here && (
          <a className="btn" href={link('dashboards', name, { case: ticked })}>
            Open the dashboard
          </a>
        )}
      </div>
      {data.unread && (
        <>
          <Problems error={data.unread} />
          <p className="note">So nobody can say what {dashboardFile(name)} drew before.</p>
        </>
      )}
      {data.other_results && tiles.some((one) => one.before && one.now) && <p className="note">Before is over the results as they were, and now over those as they are.</p>}
      {tiles.map((one, at) => (
        <Tile key={at} {...one} labels={data.labels} />
      ))}
      {same > 0 && (
        <p className="note">
          {tiles.length > 0 ? (same === 1 ? 'One other tile is as it was' : `${same} other tiles are as they were`) : 'Every tile is as it was'}
          {moved > 0 && `, ${moved === same ? '' : `${moved} of them `}in another place`}.
        </p>
      )}
    </>
  )
}

const nameOfTile = ({ title, text }: DrawnTile) => title || (text === null ? 'No title' : 'Text')

function Tile({ keys, before, now, labels }: ChangedTile & { labels: Labels }) {
  const title = nameOfTile((now ?? before)!)
  const sides = [['Before', before] as const, ['Now', now] as const]
  return (
    <section aria-label={title}>
      <h4>
        {title} <small>{before && now ? <Keys keys={keys} /> : now ? 'new' : 'removed'}</small>
      </h4>
      <div className="sides">
        {sides.map(
          ([side, tile]) =>
            tile && (
              <div key={side} className="tile" role="group" aria-label={side}>
                {before && now && (
                  <p className="side">
                    {side} {keys.includes('title') && <b>{nameOfTile(tile)}</b>}
                  </p>
                )}
                {keys.includes('description') && <p className="note">{tile.description || 'No description.'}</p>}
                <Whole of={tile} what="This chart">
                  {tile.text !== null ? <Words markdown={tile.text} /> : tile.summary ? <p>{SUMMARIES[tile.summary]}</p> : <Drawing shown={tile} labels={labels} height={230} />}
                </Whole>
              </div>
            ),
        )}
      </div>
    </section>
  )
}

const SUMMARIES = { figures: 'The key figures of the cases, as a table.', differences: 'What makes each case differ from the reference, as a table.' }

/** What has changed, by the words that the files have for it. */
const Keys = ({ keys }: { keys: string[] }) =>
  keys.length > 0 && (
    <>
      changed:{' '}
      {keys.map((key, at) => (
        <span key={key}>
          {at > 0 && ', '}
          <code>{key}</code>
        </span>
      ))}
    </>
  )
