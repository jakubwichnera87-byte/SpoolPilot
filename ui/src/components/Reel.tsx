import { memo, useId } from "react";

/** Axonometric spool. The wound core scales with the square root of the remaining volume. */
export const Reel = memo(function Reel({ color, fraction = 1 }: { color: string; fraction?: number }) {
  const id = "sp" + useId().replace(/[^a-z0-9]/gi, "");
  const paint = (key: string) => `url(#${id}${key})`;
  const r = Math.sqrt(23 ** 2 + (66 ** 2 - 23 ** 2) * Math.max(0, Math.min(1, fraction)));
  const winding = `M82 ${-r} a${r * .62} ${r} 0 0 0 0 ${2 * r}`;
  return (
    <svg viewBox="0 0 270 210" aria-hidden="true" className="reel" style={{ color }}>
      <defs>
        <linearGradient id={id + "edge"} x1="0" x2="0" y1="0" y2="1">
          {["#d1d8dd","#59616b","#1e252c","#4e5864","#090c10"].map((c,i) =>
            <stop key={c} offset={[0,.09,.38,.7,1][i]} stopColor={c}/>)}
        </linearGradient>
        <linearGradient id={id + "face"} x1="0" x2="1" y1="0" y2=".9">
          <stop stopColor="#626c77"/><stop offset=".32" stopColor="#333b43"/>
          <stop offset=".74" stopColor="#181e25"/><stop offset="1" stopColor="#353b41"/>
        </linearGradient>
        <linearGradient id={id + "sheen"} x1="0" x2="0" y1="0" y2="1">
          {[[0,.46],[.06,.08],[.23,.56],[.46,0],[.65,.18],[.88,.64],[1,.85]].map(([offset,opacity],i) =>
            <stop key={i} offset={offset} stopOpacity={opacity} stopColor={i === 2 ? "#fff" : "#000"}/>)}
        </linearGradient>
        <radialGradient id={id + "shadow"}>
          <stop stopOpacity=".75"/><stop offset="1" stopOpacity="0"/>
        </radialGradient>
      </defs>
      <ellipse cx="136" cy="188" rx="115" ry="17" fill={paint("shadow")}/>
      <g transform="translate(0 136) rotate(-14 135 0) translate(0 -35)">
        <ellipse cx="78" rx="49" ry="78" fill={paint("edge")}/>
        <ellipse cx="83" rx="49" ry="78" fill={paint("face")} stroke="#727983"/>
        <ellipse cx="83" rx="46" ry="74" fill="#12171e" stroke="#11161a"/>
        <path d={winding + "h102v-" + (2*r) + "Z"} fill="currentColor"/>
        <path d={winding + "h102v-" + (2*r) + "Z"} fill={paint("sheen")}/>
        {Array.from({ length: 60 },(_,i) => (
          <path key={i} d={winding} transform={`translate(${i * 1.7},0)`} stroke={i % 3 ? "#000" : "#fff"} strokeOpacity=".24" strokeWidth=".78" fill="none"/>
        ))}
        <ellipse cx="180" rx="49" ry="78" fill={paint("edge")}/>
        <g transform="translate(186 0) scale(.63 1)">
          <circle r="78" fill={paint("face")} stroke="#747e89" strokeWidth="1.4"/>
          <circle r="73" fill="none" stroke="#0a0e13" strokeWidth="3"/>
          <circle r="70" fill="none" stroke="#87939e" opacity=".55"/>
          {Array.from({ length: 12 },(_,i) => (
            <g key={i} transform={`rotate(${i*30})`}>
              <path d="M-5 -62 Q0 -64 5 -62 L4 -40 Q0 -37 -4 -40Z" fill="#0b1014" stroke="#485159" strokeWidth="1.5"/>
              <path d="M-3 -59 H2 L1 -41 H-3Z" fill="currentColor" opacity={r > 45 ? .77 : .1}/>
              <circle cy="-67" r="1.35" fill="#0b1014"/>
            </g>
          ))}
          <circle r="32" fill={paint("edge")} stroke="#161c22" strokeWidth="2"/>
          <circle r="28" fill={paint("face")}/>
          <circle r="21" fill="#080d12" stroke="#717880"/>
          <path d="M-7 -19 A21 21 0 0 1 -7 19 Q14 0 -7 -19" fill="#202830"/>
        </g>
      </g>
    </svg>
  );
});
