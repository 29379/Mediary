// The item form's draft and the PATCH it becomes, pure.
import type { SideItem, SideItemPatch } from '../../shared/api/client.ts';

export interface ItemDraft {
  name: string;
  category: string;
  rating: string;
  note: string;
}

export function draftOf(item: SideItem | null, defaultCategory: string): ItemDraft {
  return {
    name: item?.name ?? '',
    category: item?.category ?? defaultCategory,
    rating: String(item?.rating ?? 0),
    note: item?.note ?? '',
  };
}

/** Only the changed fields; an emptied note is cleared. */
export function itemPatch(item: SideItem, draft: ItemDraft): SideItemPatch {
  const note = draft.note.trim();
  const patch: SideItemPatch = { clear: [] };
  if (draft.name.trim() !== item.name) patch.name = draft.name.trim();
  if (draft.category.trim() !== item.category) patch.category = draft.category.trim();
  if (Number(draft.rating) !== item.rating) patch.rating = Number(draft.rating);
  if (note === '' && item.note !== null) patch.clear = ['note'];
  if (note !== '' && note !== item.note) patch.note = note;
  return patch;
}
