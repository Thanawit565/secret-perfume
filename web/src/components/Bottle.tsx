// ขวดน้ำหอมที่เติมเป็นชั้นตามวัตถุดิบที่เลือก — ตกแต่งล้วน (สีจากกลุ่มกลิ่น ความสูงจากสัดส่วนของ rule engine)
// ใช้ div + CSS transition (ไม่ใช้ SVG height เพราะบางเบราว์เซอร์ไม่ animate) · render ฝั่ง server ได้ (ไม่มี hook)

export interface BottleLayer {
  key: string;
  colors: string[];
  share: number; // 0–1 ของส่วนที่เป็นของเหลว
  label?: string;
}

interface Props {
  layers: BottleLayer[]; // ล่างขึ้นบน: ฐาน -> กลาง -> ต้น
  fill?: number; // ของเหลวสูงสุดกี่ % ของตัวขวด
  drop?: { key: number; color: string } | null;
  bubbles?: boolean;
  className?: string;
}

const gradient = (colors: string[]) =>
  colors.length > 1 ? `linear-gradient(90deg, ${colors.join(', ')})` : colors[0] ?? 'transparent';

export default function Bottle({ layers, fill = 82, drop = null, bubbles = false, className = '' }: Props) {
  const total = layers.reduce((n, l) => n + l.share, 0) || 1;
  return (
    <div className={'relative mx-auto w-32 select-none ' + className} aria-hidden="true" data-testid="bottle">
      {/* ฝา + คอขวด */}
      <div className="mx-auto h-5 w-12 rounded-t-md bg-gradient-to-b from-stone-700 to-stone-400 shadow-inner" />
      <div className="mx-auto h-5 w-7 border-x-2 border-herb-500/70 bg-white/5" />
      {/* ตัวขวด */}
      <div className="relative h-44 overflow-hidden rounded-[2.2rem] border-2 border-herb-500/70 bg-white/5 shadow-[inset_0_0_24px_rgba(192,123,255,0.45),0_0_32px_rgba(143,52,232,0.45)] backdrop-blur-sm">
        <div className="absolute inset-x-0 bottom-0 flex flex-col-reverse transition-[height] duration-700 ease-out"
          style={{ height: `${layers.length ? fill : 0}%` }}>
          {layers.map((l) => (
            <div key={l.key} data-layer={l.key} title={l.label}
              className="relative w-full transition-[height,background] duration-700 ease-out"
              style={{ height: `${(l.share / total) * 100}%`, background: gradient(l.colors), opacity: 0.88 }}>
              <div className="absolute inset-x-0 top-0 h-1.5 bg-white/35" />
            </div>
          ))}
        </div>
        {bubbles && layers.length > 0 && (
          <>
            <span className="bubble absolute bottom-3 left-[30%] h-2 w-2 rounded-full bg-white/70" />
            <span className="bubble absolute bottom-6 left-[60%] h-1.5 w-1.5 rounded-full bg-white/70" style={{ animationDelay: '1.1s' }} />
            <span className="bubble absolute bottom-2 left-[45%] h-1 w-1 rounded-full bg-white/70" style={{ animationDelay: '2.2s' }} />
          </>
        )}
        {/* แสงสะท้อนบนแก้ว */}
        <div className="pointer-events-none absolute left-3 top-4 h-28 w-3 rounded-full bg-white/25" />
      </div>
      {drop && (
        <span key={drop.key} className="drop absolute left-1/2 top-2 h-4 w-3 rounded-[50%_50%_50%_50%/60%_60%_40%_40%] shadow"
          style={{ background: drop.color }} />
      )}
    </div>
  );
}
