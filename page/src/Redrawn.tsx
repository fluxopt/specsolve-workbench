/** The boards that a change reaches: each chart that is written otherwise, as it was beside what it is. */
import { boardFile, useChangedBoard, type Changes, type Labels, type Redrawn as Pair, type Shown } from './api'
import { Drawing } from './Explore'
import { Problems, Segment, Whole, Words } from './parts'
import { go, link, said } from './place'
import { useWorkspace } from './workspace'

export function Redrawn({ boards, since }: { boards: Changes['boards']; since: 'HEAD' | 'main' }) {
  const { place, project } = useWorkspace()
  const asked = place.asked.get('board')
  const name = boards.find((one) => one === asked) ?? boards[0]
  if (name === undefined) return null
  return (
    <section aria-label="What it shows" className="redrawn">
      <h2>What it shows</h2>
      {boards.length > 1 && (
        <Segment of={boards.map((one) => [one, project.dashboards[one] ?? one] as const)} on={name} pick={(one) => go(link('review', '', said(place.asked, 'board', [one])))} name="Board" />
      )}
      <Board key={name} name={name} since={since} />
    </section>
  )
}

function Board({ name, since }: { name: string; since: 'HEAD' | 'main' }) {
  const { project, cases, chosen } = useWorkspace()
  const { data, error } = useChangedBoard(since, name, project.by, cases)
  if (error) return <Problems error={error} />
  if (!data) return <p className="note">Drawing it as it was and as it is…</p>
  const { tiles, same, moved } = data
  const here = name in project.dashboards
  return (
    <>
      <div className="head">
        <h3>
          {data.title} <small>{here ? <By keys={data.by} /> : 'removed'}</small>
        </h3>
        {here && (
          <a className="btn" href={link('boards', name, { case: chosen })}>
            Open the board
          </a>
        )}
      </div>
      {data.unread && (
        <>
          <Problems error={data.unread} />
          <p className="note">So nobody can say what {boardFile(name)} drew before.</p>
        </>
      )}
      {data.apart && tiles.some((one) => one.was && one.now) && <p className="note">Before is over the results as they were, and now over those as they are.</p>}
      {tiles.map((one, at) => (
        <Tile key={at} of={one} labels={data.labels} />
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

const named = ({ title, text }: Shown) => title || (text === null ? 'No title' : 'Text')

function Tile({ of: { by, was, now }, labels }: { of: Pair; labels: Labels }) {
  const title = named((now ?? was)!)
  const sides = [['Before', was] as const, ['Now', now] as const]
  return (
    <section aria-label={title}>
      <h4>
        {title} <small>{was && now ? <By keys={by} /> : now ? 'new' : 'removed'}</small>
      </h4>
      <div className="sides">
        {sides.map(
          ([side, tile]) =>
            tile && (
              <div key={side} className="tile" role="group" aria-label={side}>
                {was && now && (
                  <p className="side">
                    {side} {by.includes('title') && <b>{named(tile)}</b>}
                  </p>
                )}
                {by.includes('description') && <p className="note">{tile.description || 'No description.'}</p>}
                <Whole of={tile} what="This chart">
                  {tile.text !== null ? <Words markdown={tile.text} /> : tile.summary ? <p>{SUMMED[tile.summary]}</p> : <Drawing shown={tile} labels={labels} height={230} />}
                </Whole>
              </div>
            ),
        )}
      </div>
    </section>
  )
}

const SUMMED = { figures: 'The key figures of the cases, as a table.', differences: 'What makes each case differ from the first, as a table.' }

/** What is written otherwise, by the words that the files have for it. */
const By = ({ keys }: { keys: string[] }) =>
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
