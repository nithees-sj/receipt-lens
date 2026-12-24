import { useCallback, useState, type CSSProperties } from 'react';
import type { CategoryTotal, DayTotal } from '../api/types';
import { formatShortDate } from '../lib/dates';
import { formatMoney } from '../lib/money';
import { Button } from './Button';
import styles from './Charts.module.css';

interface BarsProps {
  rows: readonly CategoryTotal[];
  currency: string;
}

/** Spending by category as one-hue bars, largest first, each with its amount at the tip. */
export function CategoryBars({ rows, currency }: BarsProps) {
  const largest = Math.max(1, ...rows.map((row) => Math.abs(row.totalMinor)));
  return (
    <ul className={styles.bars}>
      {rows.map((row) => {
        // A share of the widest bar; refunds that leave a category negative show no bar.
        const share = Math.max(0, row.totalMinor) / largest;
        const width = { width: `calc(${String(share)} * (100% - 7.5rem))` } as CSSProperties;
        return (
          <li key={row.category} className={styles.bar}>
            <span className={styles.barLabel}>
              {row.category}
              <span className="visually-hidden">
                , {row.billCount} {row.billCount === 1 ? 'bill' : 'bills'}
              </span>
            </span>
            <span className={styles.barTrack}>
              {share > 0 && <span className={styles.barFill} style={width} aria-hidden="true" />}
              <span className={`${styles.barValue} numbers`}>
                {formatMoney(row.totalMinor, currency)}
              </span>
            </span>
          </li>
        );
      })}
    </ul>
  );
}

interface DaysProps {
  month: string;
  days: readonly DayTotal[];
  currency: string;
}

const HEIGHT = 184;
const TOP = 22;
const BOTTOM = 22;
const MAX_COLUMN = 18;
const GAP = 2;

function daysIn(month: string): number {
  const [year, monthNumber] = month.split('-').map(Number);
  return new Date(Date.UTC(year ?? 2000, monthNumber ?? 1, 0)).getUTCDate();
}

/** A clean round step for the value axis: 1, 2 or 5 times a power of ten. */
function niceStep(maxMinor: number): number {
  const rough = maxMinor / 3;
  const power = 10 ** Math.floor(Math.log10(Math.max(rough, 100)));
  const multiple = [1, 2, 5, 10].find((m) => m * power >= rough) ?? 10;
  return multiple * power;
}

/** Axis labels in whole units with no decimals: ₹0, ₹500, ₹1,000. */
function tickLabel(minor: number, currency: string): string {
  return formatMoney(minor, currency).replace(/\.\d+$/, '');
}

function useWidth(): [(element: HTMLDivElement | null) => void, number] {
  const [width, setWidth] = useState(0);
  const observe = useCallback((element: HTMLDivElement | null) => {
    if (!element) return undefined;
    const observer = new ResizeObserver(([entry]) => {
      if (entry) setWidth(Math.round(entry.contentRect.width));
    });
    observer.observe(element);
    return () => {
      observer.disconnect();
    };
  }, []);
  return [observe, width];
}

/** Spending by day as thin columns. Hover shows a day; the table view lists every day. */
export function DayColumns({ month, days, currency }: DaysProps) {
  const [active, setActive] = useState<number | null>(null);
  const [asTable, setAsTable] = useState(false);
  const [measure, width] = useWidth();
  const count = daysIn(month);
  const totals = new Map(days.map((day) => [Number(day.date.slice(8, 10)), day.totalMinor]));
  const values = Array.from({ length: count }, (_, index) => totals.get(index + 1) ?? 0);
  const largest = Math.max(...values, 1);
  const step = niceStep(largest);
  const top = step * Math.ceil(largest / step);
  const plotBottom = HEIGHT - BOTTOM;
  const plotHeight = plotBottom - TOP;
  const band = width / count;
  const column = Math.max(2, Math.min(MAX_COLUMN, band - GAP));
  const busiest = values.indexOf(Math.max(...values));
  const y = (value: number): number => plotBottom - (Math.max(0, value) / top) * plotHeight;
  const ticks = [0, step, step * 2, step * 3].filter((tick) => tick <= top);
  const labelled = new Set([1, 8, 15, 22, count]);
  const activeDay = active === null ? null : `${month}-${String(active + 1).padStart(2, '0')}`;
  const centre = (index: number): number => index * band + band / 2;

  return (
    <div className={styles.days}>
      {asTable ? (
        <table className={styles.table}>
          <caption className="visually-hidden">Spending by day</caption>
          <thead>
            <tr>
              <th scope="col">Day</th>
              <th scope="col">Spent</th>
            </tr>
          </thead>
          <tbody>
            {days.map((day) => (
              <tr key={day.date}>
                <td>{formatShortDate(day.date)}</td>
                <td>{formatMoney(day.totalMinor, currency)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className={styles.plot} ref={measure}>
          {width > 0 && (
            <svg
              width={width}
              height={HEIGHT}
              role="img"
              aria-label={`Spending by day. The busiest day was the ${String(busiest + 1)}, with ${formatMoney(values[busiest] ?? 0, currency)}. Choose Show as a table to hear every day.`}
            >
              {ticks.map((tick) => (
                <g key={tick}>
                  <line className={styles.grid} x1={0} x2={width} y1={y(tick)} y2={y(tick)} />
                  {tick > 0 && (
                    <text className={styles.axis} x={0} y={y(tick) - 4}>
                      {tickLabel(tick, currency)}
                    </text>
                  )}
                </g>
              ))}
              {values.map((value, index) => {
                const x = centre(index) - column / 2;
                const height = plotBottom - y(value);
                const radius = Math.min(4, height, column / 2);
                return (
                  <g key={index}>
                    <rect
                      className={styles.hit}
                      x={index * band}
                      y={0}
                      width={band}
                      height={plotBottom}
                      onPointerEnter={() => {
                        setActive(index);
                      }}
                      onPointerLeave={() => {
                        setActive(null);
                      }}
                    />
                    {value > 0 && (
                      <path
                        className={[styles.column, active === index && styles.active]
                          .filter(Boolean)
                          .join(' ')}
                        d={`M${String(x)} ${String(plotBottom)}V${String(y(value) + radius)}q0 -${String(radius)} ${String(radius)} -${String(radius)}h${String(column - 2 * radius)}q${String(radius)} 0 ${String(radius)} ${String(radius)}V${String(plotBottom)}z`}
                      />
                    )}
                    {index === busiest && value > 0 && (
                      <text
                        className={styles.axis}
                        x={Math.min(Math.max(centre(index), 40), width - 40)}
                        y={y(value) - 6}
                        textAnchor="middle"
                      >
                        {tickLabel(value, currency)}
                      </text>
                    )}
                    {labelled.has(index + 1) && (
                      <text
                        className={styles.axis}
                        x={centre(index)}
                        y={HEIGHT - 4}
                        textAnchor="middle"
                      >
                        {index + 1}
                      </text>
                    )}
                  </g>
                );
              })}
            </svg>
          )}
          {active !== null && activeDay && (
            <div
              className={styles.tooltip}
              style={{
                left: `${String(centre(active))}px`,
                top: `${String(y(values[active] ?? 0))}px`,
              }}
            >
              <strong>{formatMoney(values[active] ?? 0, currency)}</strong>
              {formatShortDate(activeDay)}
            </div>
          )}
        </div>
      )}
      <span className={styles.toggle}>
        <Button
          variant="quiet"
          onPress={() => {
            setAsTable((value) => !value);
          }}
        >
          {asTable ? 'Show as a chart' : 'Show as a table'}
        </Button>
      </span>
    </div>
  );
}
