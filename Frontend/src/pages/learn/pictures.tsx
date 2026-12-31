import React from 'react';

const UP = '#00e676', DOWN = '#ff3d57', BLUE = '#3b82f6', GOLD = '#fbbf24', VIOLET = '#a78bfa', GREY = '#a0a0b0', INK = '#f5f5f7';
type C = [open: number, high: number, low: number, close: number];

const Text: React.FC<{ x: number; y: number; children: React.ReactNode; color?: string; end?: boolean; mid?: boolean }> = ({ x, y, children, color = GREY, end, mid }) => (
  <text x={x} y={y} fill={color} fontSize="13" textAnchor={end ? 'end' : mid ? 'middle' : 'start'}>{children}</text>
);
const Candle: React.FC<{ x: number; c: C; w?: number; dim?: boolean }> = ({ x, c: [o, h, l, c], w = 16, dim }) => {
  const color = c >= o ? UP : DOWN;
  return <g opacity={dim ? 0.55 : 1}><line x1={x} x2={x} y1={200 - h} y2={200 - l} stroke={color} strokeWidth="2" /><rect x={x - w / 2} y={200 - Math.max(o, c)} width={w} height={Math.max(2, Math.abs(o - c))} rx="2" fill={color} /></g>;
};
const Line: React.FC<{ y: number; from?: number; to?: number; color?: string; dash?: boolean }> = ({ y, from = 20, to = 460, color = BLUE, dash }) => (
  <line x1={from} x2={to} y1={y} y2={y} stroke={color} strokeWidth="1.5" strokeDasharray={dash ? '5 4' : undefined} />
);
const Box: React.FC<{ label: string; children: React.ReactNode; h?: number }> = ({ label, children, h = 230 }) => (
  <svg viewBox={`0 0 480 ${h}`} role="img" aria-label={label} className="w-full max-w-xl mx-auto block" fontFamily="Inter, sans-serif">{children}</svg>
);
const bars = (v: number[], x0: number, step: number, base: number) => v.map((d, i) => <rect key={i} x={x0 + i * step - 8} width="16" rx="2" y={d > 0 ? base - d : base} height={Math.abs(d)} fill={d > 0 ? UP : DOWN} opacity="0.85" />);
const path = (p: [number, number][]) => p.map(([x, y], i) => `${i ? 'L' : 'M'}${x} ${y}`).join('');

const Sell: React.FC<{ exits?: boolean }> = ({ exits }) => (
  <Box label={exits ? 'Sell setup with stop above the sweep, first target at the middle and main target at the low' : 'Sell setup: candle 2 sweeps the high of candle 1 and closes back inside'}>
    <Line y={60} /><Line y={170} />
    <Text x={20} y={53}>Range high</Text><Text x={20} y={187}>Range low</Text>
    <Candle x={150} c={[60, 140, 30, 120]} w={34} /><Text x={150} y={215} mid>Candle 1</Text>
    <Candle x={220} c={[120, 172, 90, 105]} w={34} /><Text x={220} y={215} mid>Candle 2</Text>
    {exits ? <>
      <Line y={22} from={245} color={DOWN} dash /><Text x={460} y={16} color={INK} end>Stop, just beyond the sweep</Text>
      <Line y={95} from={245} color={GREY} /><Text x={460} y={89} color={INK} end>Entry</Text>
      <Line y={115} from={245} color={UP} dash /><Text x={460} y={130} color={INK} end>Target 1, the middle</Text>
      <Line y={170} from={245} color={UP} /><Text x={460} y={187} color={INK} end>Main target, the other side</Text>
    </> : <>
      <Text x={245} y={34} color={GOLD}>The sweep: beyond the high</Text>
      <Text x={245} y={80} color={INK}>Closes back inside: sell</Text>
      <Candle x={300} c={[104, 112, 72, 78]} dim /><Candle x={326} c={[78, 90, 60, 64]} dim /><Candle x={352} c={[64, 68, 28, 34]} dim />
      <Text x={376} y={150}>Target: the low</Text>
    </>}
  </Box>
);

const HOURS: Record<string, number[]> = {
  NAS100: [97, 89, 87, 86, 78, 75, 73, 79, 82, 90, 94, 88, 85, 90, 101, 124, 147, 143, 126, 124, 119, 119, 108, 95],
  Gold: [103, 94, 97, 108, 100, 96, 90, 96, 100, 100, 99, 99, 99, 102, 104, 112, 113, 109, 103, 97, 95, 96, 94, 93],
};

const PICTURES = {
  sell: () => <Sell />,
  exits: () => <Sell exits />,
  levels: () => (
    <Box label="Yesterday's high, two equal highs, the Asian session low and an hourly low drawn as lines above and below price">
      <Line y={28} color={GOLD} dash /><Text x={460} y={22} end color={INK}>Yesterday's high</Text>
      <Line y={66} color={GOLD} dash /><Text x={460} y={60} end color={INK}>Two equal highs</Text>
      <Line y={150} color={GOLD} dash /><Text x={460} y={166} end color={INK}>Asian session low</Text>
      <Line y={192} color={GOLD} dash /><Text x={460} y={208} end color={INK}>Hourly low</Text>
      <path d={path([[30, 120], [60, 80], [80, 68], [100, 98], [122, 192], [150, 130], [180, 68], [205, 110], [230, 150], [250, 128], [275, 105]])} fill="none" stroke={BLUE} strokeWidth="2.5" strokeLinejoin="round" />
      <circle cx="275" cy="105" r="5" fill={BLUE} /><Text x={286} y={110} color={INK}>Price now</Text>
      <circle cx="80" cy="68" r="4" fill={GOLD} /><circle cx="180" cy="68" r="4" fill={GOLD} />
    </Box>
  ),
  structure: () => (
    <Box label="Price makes higher highs and higher lows, then closes below the last low">
      <path d={path([[25, 185], [85, 110], [120, 145], [190, 65], [230, 105], [300, 30], [345, 75], [375, 60], [425, 150]])} fill="none" stroke={BLUE} strokeWidth="2.5" strokeLinejoin="round" />
      <Line y={105} from={215} to={455} color={GOLD} dash />
      {[[85, 98, 'High'], [190, 53, 'Higher high'], [300, 20, 'Higher high']].map(([x, y, t]) => <Text key={`${x}`} x={x as number} y={y as number} mid>{t}</Text>)}
      {[[120, 164, 'Low'], [230, 124, 'Higher low']].map(([x, y, t]) => <Text key={`${x}`} x={x as number} y={y as number} mid>{t}</Text>)}
      <circle cx="401" cy="105" r="5" fill={DOWN} /><Text x={392} y={175} end color={INK}>Closes below the last low: broken</Text>
    </Box>
  ),
  delta: () => (
    <Box label="Six candles with delta bars below and the running total as a line">
      {([[60, 90, 55, 85], [85, 120, 80, 115], [115, 125, 100, 108], [108, 150, 104, 145], [145, 150, 118, 124], [124, 128, 95, 100]] as C[]).map((c, i) => <Candle key={i} x={110 + i * 50} c={[c[0] + 40, c[1] + 40, c[2] + 40, c[3] + 40]} />)}
      <Line y={165} color="#ffffff33" />{bars([14, 20, -6, 24, -16, -22], 110, 50, 165)}
      <path d={path([[110, 205], [160, 192], [210, 196], [260, 180], [310, 191], [360, 205]])} fill="none" stroke={VIOLET} strokeWidth="2.5" />
      <Text x={20} y={90}>Price</Text><Text x={20} y={160}>Delta</Text><Text x={20} y={205}>Total</Text>
    </Box>
  ),
  absorb: () => (
    <Box label="The largest buying bar sits under a candle that closes in its lower half">
      {([[50, 78, 46, 74], [74, 100, 70, 96], [96, 122, 92, 118], [118, 156, 112, 122], [122, 126, 84, 88], [88, 92, 58, 62]] as C[]).map((c, i) => <Candle key={i} x={110 + i * 50} c={[c[0] + 30, c[1] + 30, c[2] + 30, c[3] + 30]} />)}
      <Line y={195} color="#ffffff33" />{bars([10, 16, 20, 50, -18, -22], 110, 50, 195)}
      <rect x="255" y="3" width="9" height="9" fill={GOLD} /><Text x={272} y={13} color={INK}>Price can't stay up</Text>
      <Text x={275} y={156} color={INK}>Heavy buying</Text>
    </Box>
  ),
  diverge: () => (
    <Box label="Price makes a higher high while running delta makes a lower high">
      <path d={path([[40, 95], [140, 45], [220, 80], [340, 20], [400, 50]])} fill="none" stroke={BLUE} strokeWidth="2.5" strokeLinejoin="round" />
      <line x1="140" y1="45" x2="340" y2="20" stroke={INK} strokeDasharray="5 4" /><Text x={352} y={22} color={INK}>Higher high</Text>
      <path d={path([[40, 205], [140, 140], [220, 185], [340, 162], [400, 195]])} fill="none" stroke={VIOLET} strokeWidth="2.5" strokeLinejoin="round" />
      <line x1="140" y1="140" x2="340" y2="162" stroke={INK} strokeDasharray="5 4" /><Text x={352} y={160} color={INK}>Lower high</Text>
      <Text x={20} y={60}>Price</Text><Text x={20} y={160}>Total delta</Text>
    </Box>
  ),
  split: () => (
    <Box label="20 percent closes at 1R, 30 percent at 2R and 50 percent at 3R" h={180}>
      {([['Target 3', '3R', 50, 25], ['Target 2', '2R', 30, 70], ['Target 1', '1R', 20, 115]] as [string, string, number, number][]).map(([name, r, part, y]) => (
        <g key={name}><Text x={20} y={y + 14} color={INK}>{name}</Text><Text x={92} y={y + 14}>{r}</Text><rect x="130" y={y} width={part * 5} height="20" rx="4" fill={BLUE} /><Text x={138 + part * 5} y={y + 14} color={INK}>{part}%</Text></g>
      ))}
      <Text x={20} y={170}>Share of the lot that closes there</Text>
    </Box>
  ),
  hours: () => (
    <Box label="Candle size per hour for NAS100 and gold. NAS100 peaks at 16:00, gold at 16:00 with a much smaller difference" h={250}>
      {Object.entries(HOURS).map(([name, v], k) => {
        const base = 105 + k * 115;
        return <g key={name}><Text x={20} y={base - 78} color={INK}>{name}</Text><Line y={base} color="#ffffff33" />
          {v.map((n, h) => <rect key={h} x={24 + h * 18} width="14" rx="2" y={base - n / 2} height={n / 2} fill={h >= 15 && h < 18 ? BLUE : '#3b82f666'}><title>{`${String(h).padStart(2, '0')}:00, ${n}`}</title></rect>)}
          {[0, 4, 8, 12, 16, 20].map((h) => <Text key={h} x={31 + h * 18} y={base + 16} mid>{String(h).padStart(2, '0')}</Text>)}
          <Text x={31 + 16 * 18} y={base - v[16] / 2 - 5} color={INK} mid>{v[16]}</Text></g>;
      })}
    </Box>
  ),
};
export type PictureName = keyof typeof PICTURES;
export const Picture: React.FC<{ name: PictureName }> = ({ name }) => PICTURES[name]();
