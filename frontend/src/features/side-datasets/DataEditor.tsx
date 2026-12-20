import {
  closestCenter,
  DndContext,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
} from '@dnd-kit/core';
import {
  SortableContext,
  sortableKeyboardCoordinates,
  useSortable,
  verticalListSortingStrategy,
} from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { useMemo, useState, type FormEvent } from 'react';

import {
  apiRequest,
  apiUpload,
  type SideDataset,
  type SideItem,
  type SideSubject,
} from '../../shared/api/client.ts';
import { useLibrary } from '../library/index.ts';
import { ImportPanel } from './ImportPanel.tsx';
import { draftOf, itemPatch, type ItemDraft } from './itemDraft.ts';
import { moveItem } from './itemOrder.ts';
import { DictionaryEditor, ParametersEditor } from './SettingsEditors.tsx';
import { useReorder, useSideEdit, useSideItems } from './sideApi.ts';

type Edit = ReturnType<typeof useSideEdit>;

/** Items need a valid rating; 0 only when the dataset treats 0 as "not rated". */
function ratingRange(dataset: SideDataset): { min: number; max: number } {
  return { min: dataset.zero_unrated ? 0 : dataset.rating_min, max: dataset.rating_max };
}

function ItemForm({
  dataset,
  item,
  label,
  onSubmit,
  onCancel,
  pending,
}: {
  dataset: SideDataset;
  item: SideItem | null;
  label: string;
  onSubmit: (draft: ItemDraft) => void;
  onCancel?: () => void;
  pending: boolean;
}) {
  const [draft, setDraft] = useState(() => draftOf(item, dataset.dictionary[0]?.category ?? ''));
  const range = ratingRange(dataset);
  const set = (patch: Partial<ItemDraft>) => {
    setDraft((current) => ({ ...current, ...patch }));
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onSubmit(draft);
    if (item === null) {
      setDraft(draftOf(null, draft.category));
    }
  };
  const listId = `side-categories-${item?.id ?? 'new'}`;
  return (
    <form className="side-item-form" aria-label={label} onSubmit={submit}>
      <label>
        Name{' '}
        <input
          required
          value={draft.name}
          onChange={(e) => {
            set({ name: e.target.value });
          }}
        />
      </label>
      <label>
        Category{' '}
        <input
          required
          list={listId}
          value={draft.category}
          onChange={(e) => {
            set({ category: e.target.value });
          }}
        />
        <datalist id={listId}>
          {dataset.dictionary.map((row) => (
            <option key={row.category} value={row.category} />
          ))}
        </datalist>
      </label>
      <label>
        Rating{' '}
        <input
          type="number"
          required
          min={range.min}
          max={range.max}
          step={1}
          value={draft.rating}
          onChange={(e) => {
            set({ rating: e.target.value });
          }}
        />
      </label>
      <label className="side-note-field">
        Note{' '}
        <input
          value={draft.note}
          onChange={(e) => {
            set({ note: e.target.value });
          }}
        />
      </label>
      <button type="submit" disabled={pending}>
        {item === null ? 'Add item' : 'Save'}
      </button>
      {onCancel && (
        <button type="button" onClick={onCancel}>
          Cancel
        </button>
      )}
    </form>
  );
}

/**
 * The item's image: the uploaded file's thumbnail. While the item is edited (`controls`), also the
 * sheet's path (which has no file in Mediary) and Upload / Replace / Remove.
 */
function ItemImage({
  item,
  params,
  edit,
  controls,
}: {
  item: SideItem;
  params: { dataset_id: string; item_id: string };
  edit: Edit;
  controls: boolean;
}) {
  if (!controls && !item.image_url) {
    return null;
  }
  return (
    <div className="side-item-image">
      {item.image_url ? (
        <img src={item.image_url} alt={`Image of ${item.name}`} loading="lazy" />
      ) : (
        item.image_path && (
          <span className="muted" title="A path from the spreadsheet; Mediary has no such file">
            Sheet image: {item.image_path}
          </span>
        )
      )}
      {controls && <ImageControls item={item} params={params} edit={edit} />}
    </div>
  );
}

function ImageControls({
  item,
  params,
  edit,
}: {
  item: SideItem;
  params: { dataset_id: string; item_id: string };
  edit: Edit;
}) {
  const upload = (file: File | undefined) => {
    if (file) {
      edit.mutate(() =>
        apiUpload('/api/side-datasets/{dataset_id}/items/{item_id}/image', params, file),
      );
    }
  };
  return (
    <>
      <label className={`upload-button${edit.isPending ? ' disabled' : ''}`}>
        {item.image_path ? 'Replace image…' : 'Upload image…'}
        <input
          type="file"
          accept="image/png,image/jpeg,image/webp,image/gif"
          className="visually-hidden"
          aria-label={`Upload an image of ${item.name}`}
          disabled={edit.isPending}
          onChange={(event) => {
            upload(event.target.files?.[0]);
            event.target.value = '';
          }}
        />
      </label>
      {item.image_path && (
        <button
          type="button"
          aria-label={`Remove the image of ${item.name}`}
          disabled={edit.isPending}
          onClick={() => {
            edit.mutate(() =>
              apiRequest('delete', '/api/side-datasets/{dataset_id}/items/{item_id}/image', {
                params,
              }),
            );
          }}
        >
          Remove image
        </button>
      )}
    </>
  );
}

function ItemRow({
  dataset,
  item,
  index,
  count,
  known,
  onMove,
  edit,
}: {
  dataset: SideDataset;
  item: SideItem;
  index: number;
  count: number;
  known: boolean;
  onMove: (from: number, to: number) => void;
  edit: Edit;
}) {
  const [editing, setEditing] = useState(false);
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition } =
    useSortable({ id: item.id });
  const params = { dataset_id: dataset.id, item_id: item.id };
  return (
    <li
      ref={setNodeRef}
      className="side-item"
      style={{ transform: CSS.Translate.toString(transform), transition }}
    >
      <div className="side-item-head">
        <button
          type="button"
          className="drag-handle"
          ref={setActivatorNodeRef}
          aria-label={`Drag ${item.name}`}
          {...attributes}
          {...listeners}
        >
          ⠿
        </button>
        <span className="side-item-number">{index + 1}.</span>
        <span className="side-item-name">{item.name}</span>
        <span className="muted">
          {known ? item.category : `? ${item.category}`} ·{' '}
          {item.rating === 0 ? 'not rated' : item.rating}
        </span>
        <span className="side-item-actions">
          <button
            type="button"
            aria-label={`Move ${item.name} up`}
            disabled={index === 0}
            onClick={() => {
              onMove(index, index - 1);
            }}
          >
            ↑
          </button>
          <button
            type="button"
            aria-label={`Move ${item.name} down`}
            disabled={index === count - 1}
            onClick={() => {
              onMove(index, index + 1);
            }}
          >
            ↓
          </button>
          <button
            type="button"
            aria-label={`Edit ${item.name}`}
            onClick={() => {
              setEditing((v) => !v);
            }}
          >
            Edit
          </button>
          <button
            type="button"
            aria-label={`Delete ${item.name}`}
            disabled={edit.isPending}
            onClick={() => {
              if (window.confirm(`Delete ${item.name}?`)) {
                edit.mutate(() =>
                  apiRequest('delete', '/api/side-datasets/{dataset_id}/items/{item_id}', {
                    params,
                  }),
                );
              }
            }}
          >
            Delete
          </button>
        </span>
      </div>
      {item.note && <p className="muted side-item-note">{item.note}</p>}
      <ItemImage item={item} params={params} edit={edit} controls={editing} />
      {editing && (
        <ItemForm
          dataset={dataset}
          item={item}
          label={`Edit ${item.name}`}
          pending={edit.isPending}
          onCancel={() => {
            setEditing(false);
          }}
          onSubmit={(draft) => {
            edit.mutate(() =>
              apiRequest('patch', '/api/side-datasets/{dataset_id}/items/{item_id}', {
                params,
                body: itemPatch(item, draft),
              }),
            );
            setEditing(false);
          }}
        />
      )}
    </li>
  );
}

function ItemList({
  dataset,
  subject,
  edit,
}: {
  dataset: SideDataset;
  subject: SideSubject;
  edit: Edit;
}) {
  const query = useSideItems(dataset.id, subject.id);
  const reorder = useReorder(dataset.id, subject.id);
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );
  const items = query.data ?? [];
  const known = new Set(dataset.dictionary.map((row) => row.category));
  const move = (from: number, to: number) => {
    const next = moveItem(items, from, to);
    if (next.some((item, i) => item.id !== items[i]?.id)) {
      reorder.mutate(next);
    }
  };
  const onDragEnd = ({ active, over }: DragEndEvent) => {
    if (over) {
      const ids = items.map((item) => item.id);
      move(ids.indexOf(String(active.id)), ids.indexOf(String(over.id)));
    }
  };
  return (
    <section className="side-section" aria-label={`Items of ${subject.label}`}>
      <h3>Items in play order</h3>
      {query.isPending && <p className="muted">Loading…</p>}
      {reorder.error && (
        <p role="alert" className="error">
          Couldn't save the order: {reorder.error.message}
        </p>
      )}
      {items.length === 0 && !query.isPending && <p className="muted">No items yet.</p>}
      <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
        <SortableContext items={items.map((i) => i.id)} strategy={verticalListSortingStrategy}>
          <ol className="side-items">
            {items.map((item, index) => (
              <ItemRow
                key={item.id}
                dataset={dataset}
                item={item}
                index={index}
                count={items.length}
                known={known.has(item.category)}
                onMove={move}
                edit={edit}
              />
            ))}
          </ol>
        </SortableContext>
      </DndContext>
      <ItemForm
        key={subject.id}
        dataset={dataset}
        item={null}
        label="Add an item"
        pending={edit.isPending}
        onSubmit={(draft) => {
          edit.mutate(() =>
            apiRequest('post', '/api/side-datasets/{dataset_id}/subjects/{subject_id}/items', {
              params: { dataset_id: dataset.id, subject_id: subject.id },
              body: {
                name: draft.name.trim(),
                category: draft.category.trim(),
                rating: Number(draft.rating),
                note: draft.note.trim() || null,
              },
            }),
          );
        }}
      />
    </section>
  );
}

function SubjectForm({
  dataset,
  subject,
  edit,
}: {
  dataset: SideDataset;
  subject: SideSubject;
  edit: Edit;
}) {
  const [label, setLabel] = useState(subject.label);
  const [short, setShort] = useState(subject.short_label);
  const [entryId, setEntryId] = useState(subject.entry_id ?? '');
  const library = useLibrary({ medium: 'game' });
  const entries = useMemo(
    () =>
      (library.data?.groups ?? [])
        .flatMap((group) => group.items)
        .map((item) => ({ id: item.entry_id, title: item.title, year: item.release_year }))
        .sort((a, b) => a.title.localeCompare(b.title)),
    [library.data],
  );
  const submit = (event: FormEvent) => {
    event.preventDefault();
    edit.mutate(() =>
      apiRequest('patch', '/api/side-datasets/{dataset_id}/subjects/{subject_id}', {
        params: { dataset_id: dataset.id, subject_id: subject.id },
        body: {
          label: label.trim(),
          short_label: short.trim(),
          entry_id: entryId === '' ? null : entryId,
          unlink_entry: entryId === '' && subject.entry_id !== null,
        },
      }),
    );
  };
  return (
    <form className="side-subject-form" aria-label="Subject" onSubmit={submit}>
      <label>
        Name{' '}
        <input
          required
          value={label}
          onChange={(e) => {
            setLabel(e.target.value);
          }}
        />
      </label>
      <label>
        Short label{' '}
        <input
          required
          value={short}
          size={8}
          onChange={(e) => {
            setShort(e.target.value);
          }}
        />
      </label>
      <label>
        Linked game{' '}
        <select
          value={entryId}
          onChange={(e) => {
            setEntryId(e.target.value);
          }}
        >
          <option value="">Not linked</option>
          {entries.map((entry) => (
            <option key={entry.id} value={entry.id}>
              {entry.year === null ? entry.title : `${entry.title} (${String(entry.year)})`}
            </option>
          ))}
        </select>
      </label>
      <button type="submit" disabled={edit.isPending}>
        Save subject
      </button>
    </form>
  );
}

function NewSubject({ dataset, edit }: { dataset: SideDataset; edit: Edit }) {
  const [label, setLabel] = useState('');
  return (
    <form
      className="side-subject-form"
      aria-label="New subject"
      onSubmit={(event) => {
        event.preventDefault();
        edit.mutate(() =>
          apiRequest('post', '/api/side-datasets/{dataset_id}/subjects', {
            params: { dataset_id: dataset.id },
            body: { label: label.trim() },
          }),
        );
        setLabel('');
      }}
    >
      <label>
        New subject{' '}
        <input
          required
          value={label}
          onChange={(e) => {
            setLabel(e.target.value);
          }}
        />
      </label>
      <button type="submit" disabled={edit.isPending}>
        Add subject
      </button>
    </form>
  );
}

/** ↑ / ↓ for the selected SUBJECT: sends the whole new subject order. */
function SubjectMoves({
  dataset,
  subject,
  edit,
}: {
  dataset: SideDataset;
  subject: SideSubject;
  edit: Edit;
}) {
  const index = dataset.subjects.findIndex((s) => s.id === subject.id);
  const move = (to: number) => {
    const ids = moveItem(dataset.subjects, index, to).map((s) => s.id);
    edit.mutate(() =>
      apiRequest('put', '/api/side-datasets/{dataset_id}/subjects/order', {
        params: { dataset_id: dataset.id },
        body: { subject_ids: ids },
      }),
    );
  };
  return (
    <span className="side-item-actions">
      <button
        type="button"
        aria-label={`Move subject ${subject.label} up`}
        disabled={index <= 0 || edit.isPending}
        onClick={() => {
          move(index - 1);
        }}
      >
        ↑
      </button>
      <button
        type="button"
        aria-label={`Move subject ${subject.label} down`}
        disabled={index === dataset.subjects.length - 1 || edit.isPending}
        onClick={() => {
          move(index + 1);
        }}
      >
        ↓
      </button>
    </span>
  );
}

/** The data editor: subjects, items (drag to reorder), dictionary, parameters, re-import. */
export function DataEditor({
  dataset,
  subjectId,
  onSubject,
}: {
  dataset: SideDataset;
  subjectId: string | null;
  onSubject: (subjectId: string) => void;
}) {
  const edit = useSideEdit(dataset.id);
  const subject = dataset.subjects.find((s) => s.id === subjectId) ?? dataset.subjects[0] ?? null;
  return (
    <div className="side-editor">
      {edit.error && (
        <p role="alert" className="error">
          {edit.error.message}{' '}
          <button
            type="button"
            onClick={() => {
              edit.reset();
            }}
          >
            Dismiss
          </button>
        </p>
      )}
      <section className="side-section" aria-label="Subjects">
        <div className="side-section-head">
          <h2>Subjects</h2>
          {subject && (
            <label>
              Subject{' '}
              <select
                value={subject.id}
                onChange={(e) => {
                  onSubject(e.target.value);
                }}
              >
                {dataset.subjects.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.label} ({s.items})
                  </option>
                ))}
              </select>
            </label>
          )}
          {subject && <SubjectMoves dataset={dataset} subject={subject} edit={edit} />}
        </div>
        {subject && (
          <SubjectForm key={subject.id} dataset={dataset} subject={subject} edit={edit} />
        )}
        <NewSubject dataset={dataset} edit={edit} />
      </section>
      {subject && <ItemList dataset={dataset} subject={subject} edit={edit} />}
      <DictionaryEditor dataset={dataset} edit={edit} />
      <ParametersEditor dataset={dataset} edit={edit} />
      <ImportPanel datasetId={dataset.id} />
    </div>
  );
}
