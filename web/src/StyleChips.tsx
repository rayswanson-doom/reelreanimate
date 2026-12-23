// One-click style presets (Anime, Roblox, Minecraft, PUBG, Pixar, Paper Cut Art). Used in the new-project form (just selects)
// and on the plan-review screen (applies to the project: the director replans in that style).
import { useEffect, useState } from 'react';
import type { StylePreset, StylePresetId } from '../../shared/types.ts';
import { api } from './api.ts';

let cache: Promise<StylePreset[]> | null = null;
const presets = () => (cache ??= api.stylePresets().catch(() => { cache = null; return []; }));

export function StyleChips({ value, onPick, disabled, hint }: { value: StylePresetId | null | undefined; onPick: (id: StylePresetId | null) => void | Promise<void>; disabled?: boolean; hint?: string }) {
  const [list, setList] = useState<StylePreset[]>([]), [busy, setBusy] = useState<string>('');
  useEffect(() => { presets().then(setList); }, []);
  if (!list.length) return null;
  const pick = async (id: StylePresetId) => { setBusy(id); try { await onPick(value === id ? null : id); } finally { setBusy(''); } };
  return (
    <div className="style-chips" role="group" aria-label="Style presets">
      {list.map((p) => (
        <button key={p.id} type="button" className={`tool-chip ${value === p.id ? 'on' : ''}`} disabled={disabled || !!busy} aria-pressed={value === p.id}
          title={p.instant_prompt} onClick={(e) => { e.stopPropagation(); void pick(p.id); }}>
          {busy === p.id ? <span className="spin-ring" /> : null}{p.label}
        </button>))}
      {hint && <span className="small faint">{hint}</span>}
    </div>
  );
}
