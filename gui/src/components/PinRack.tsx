// The ten pins as seen from the approach: 7–10 at the back, the head pin in front. A pin up is
// filled; a pin down is a dashed ring. With `onToggle` each pin is a button (the pinsetter's
// controller), otherwise a picture.
const ROWS = [[7, 8, 9, 10], [4, 5, 6], [2, 3], [1]]

export function PinRack({ standing, onToggle, size = 44 }: { standing: number[]; onToggle?: (pin: number) => void; size?: number }) {
  const up = new Set(standing)
  const label = up.size ? `Pins standing: ${[...up].sort((a, b) => a - b).join(', ')}` : 'All pins down'
  return (
    <div className="rack" role={onToggle ? 'group' : 'img'} aria-label={label}>
      {ROWS.map((row) => (
        <div className="rack-row" key={row[0]}>
          {row.map((pin) => {
            const cls = `pin ${up.has(pin) ? 'up' : 'down'}`
            const style = { width: size, height: size }
            return onToggle
              ? <button key={pin} type="button" className={cls} style={style} aria-pressed={up.has(pin)}
                  aria-label={`Pin ${pin} ${up.has(pin) ? 'standing' : 'down'}`} onClick={() => onToggle(pin)}>{pin}</button>
              : <span key={pin} className={cls} style={style} aria-hidden="true">{pin}</span>
          })}
        </div>
      ))}
    </div>
  )
}
