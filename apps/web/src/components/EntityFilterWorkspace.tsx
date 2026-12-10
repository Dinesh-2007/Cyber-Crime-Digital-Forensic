import { useEffect, useMemo, useRef, useState } from 'react'
import { ChevronDown, Filter, Search, SlidersHorizontal, X } from 'lucide-react'
import type { EntityExplorerFilters, EntityFacetsResponse } from '../types'

export type MultiSelectOption = {
  value: string
  label: string
  count?: number
  group?: string
}

export function SearchableMultiSelect({
  label,
  placeholder,
  options,
  selected,
  onChange,
  disabled = false,
}: {
  label: string
  placeholder: string
  options: MultiSelectOption[]
  selected: string[]
  onChange: (next: string[]) => void
  disabled?: boolean
}) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const wrapRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const handleOutside = (event: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(event.target as Node)) {
        setOpen(false)
      }
    }
    const handleEsc = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', handleOutside)
    window.addEventListener('keydown', handleEsc)
    return () => {
      document.removeEventListener('mousedown', handleOutside)
      window.removeEventListener('keydown', handleEsc)
    }
  }, [open])

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase()
    if (!needle) return options
    return options.filter((opt) => `${opt.label} ${opt.value} ${opt.group || ''}`.toLowerCase().includes(needle))
  }, [options, query])

  const toggle = (val: string) => {
    onChange(selected.includes(val) ? selected.filter((item) => item !== val) : [...selected, val])
  }

  const summaryText =
    selected.length === 0
      ? placeholder
      : selected.length === 1
        ? options.find((o) => o.value === selected[0])?.label || selected[0]
        : `${selected.length} selected`

  return (
    <div className="multi-select-wrap" ref={wrapRef}>
      <button
        type="button"
        className={`multi-select-trigger ${selected.length > 0 ? 'has-selection' : ''}`}
        aria-label={label}
        aria-expanded={open}
        disabled={disabled}
        onClick={() => setOpen((prev) => !prev)}
      >
        <span className="multi-select-label">{label}</span>
        <span className="multi-select-value">{summaryText}</span>
        {selected.length > 0 && <span className="multi-select-badge">{selected.length}</span>}
        <ChevronDown size={14} className={open ? 'rotate-180' : ''} />
      </button>

      {open && (
        <div className="multi-select-popover" role="dialog" aria-label={`${label} options`}>
          <div className="multi-select-search">
            <Search size={14} />
            <input
              autoFocus
              aria-label={`Search ${label}`}
              placeholder={`Search ${label.toLowerCase()}…`}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            {selected.length > 0 && (
              <button type="button" className="text-action" onClick={() => onChange([])}>
                Clear
              </button>
            )}
          </div>
          <div className="multi-select-list">
            {!filtered.length ? (
              <div className="multi-select-empty">No matching options</div>
            ) : (
              filtered.map((opt) => (
                <label key={opt.value} className="multi-select-option">
                  <input
                    type="checkbox"
                    checked={selected.includes(opt.value)}
                    onChange={() => toggle(opt.value)}
                  />
                  <span className="multi-select-option-copy">
                    <b>{opt.label}</b>
                    {opt.group && <small>{opt.group}</small>}
                  </span>
                  {typeof opt.count === 'number' && <span className="multi-select-count mono">{opt.count}</span>}
                </label>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  )
}

const EMPTY_ENTITY_FILTERS: EntityExplorerFilters = {
  categories: [],
  subcategories: [],
  record_kind: 'ALL',
  evidence_ids: [],
  datasets: [],
  date_from: '',
  date_to: '',
  validation_statuses: [],
  mapping_statuses: [],
  extraction_methods: [],
  min_occurrences: undefined,
  max_occurrences: undefined,
  connectivity: 'ALL',
  match_mode: 'PARTIAL',
  search: '',
  num_min: undefined,
  num_max: undefined,
  suspicious: 'ALL',
  sort_by: 'occurrences',
  sort_dir: 'desc',
  page: 1,
  page_size: 50,
}

export function EntityFilterWorkspace({
  facets,
  filters,
  onChange,
  counts,
}: {
  facets?: EntityFacetsResponse
  filters: EntityExplorerFilters
  onChange: (next: EntityExplorerFilters) => void
  counts?: { entities: number; attributes: number; total: number }
}) {
  const [advancedOpen, setAdvancedOpen] = useState(false)

  const patch = (partial: Partial<EntityExplorerFilters>) => {
    onChange({ ...filters, ...partial, page: 1 })
  }

  const categoryOptions: MultiSelectOption[] = useMemo(
    () =>
      (facets?.categories ?? [])
        .filter((cat) => cat.key !== 'ALL')
        .map((cat) => ({
          value: cat.key,
          label: cat.label,
          count: cat.count,
        })),
    [facets?.categories],
  )

  const subcategoryOptions: MultiSelectOption[] = useMemo(() => {
    const cats = (facets?.categories ?? []).filter((cat) => cat.key !== 'ALL')
    const activeCats = filters.categories?.length
      ? cats.filter((cat) => filters.categories!.includes(cat.key))
      : cats
    const seen = new Map<string, MultiSelectOption>()
    activeCats.forEach((cat) => {
      cat.subcategories.forEach((sub) => {
        if (!seen.has(sub.key)) {
          seen.set(sub.key, {
            value: sub.key,
            label: sub.label,
            count: sub.count,
            group: cat.label,
          })
        }
      })
    })
    return [...seen.values()]
  }, [facets?.categories, filters.categories])

  const evidenceOptions: MultiSelectOption[] = useMemo(
    () =>
      (facets?.evidence_files ?? []).map((ev) => ({
        value: ev.id,
        label: ev.filename,
        count: ev.count,
      })),
    [facets?.evidence_files],
  )

  const datasetOptions: MultiSelectOption[] = useMemo(
    () =>
      (facets?.datasets ?? []).map((ds) => ({
        value: ds.key,
        label: ds.label,
        count: ds.count,
      })),
    [facets?.datasets],
  )

  const validationOptions: MultiSelectOption[] = useMemo(
    () =>
      (facets?.validation_statuses ?? []).map((item) => ({
        value: item.key,
        label: item.label,
        count: item.count,
      })),
    [facets?.validation_statuses],
  )

  const mappingOptions: MultiSelectOption[] = useMemo(
    () =>
      (facets?.mapping_statuses ?? []).map((item) => ({
        value: item.key,
        label: item.label,
        count: item.count,
      })),
    [facets?.mapping_statuses],
  )

  const extractionOptions: MultiSelectOption[] = useMemo(
    () =>
      (facets?.extraction_methods ?? []).map((item) => ({
        value: item.key,
        label: item.label,
        count: item.count,
      })),
    [facets?.extraction_methods],
  )

  const activeAdvancedCount =
    (filters.evidence_ids?.length ? 1 : 0) +
    (filters.datasets?.length ? 1 : 0) +
    (filters.date_from || filters.date_to ? 1 : 0) +
    (filters.validation_statuses?.length ? 1 : 0) +
    (filters.mapping_statuses?.length ? 1 : 0) +
    (filters.extraction_methods?.length ? 1 : 0) +
    (filters.min_occurrences != null || filters.max_occurrences != null ? 1 : 0) +
    (filters.connectivity && filters.connectivity !== 'ALL' ? 1 : 0) +
    (filters.num_min != null || filters.num_max != null ? 1 : 0) +
    (filters.suspicious && filters.suspicious !== 'ALL' ? 1 : 0)

  // Build removable active filter chips
  const activeChips: { id: string; label: string; onRemove: () => void }[] = []
  filters.categories?.forEach((catKey) => {
    const label = categoryOptions.find((o) => o.value === catKey)?.label || catKey
    activeChips.push({
      id: `cat-${catKey}`,
      label: `Category: ${label}`,
      onRemove: () => patch({ categories: filters.categories!.filter((k) => k !== catKey) }),
    })
  })
  filters.subcategories?.forEach((subKey) => {
    const label = subcategoryOptions.find((o) => o.value === subKey)?.label || subKey
    activeChips.push({
      id: `sub-${subKey}`,
      label: `Parameter: ${label}`,
      onRemove: () => patch({ subcategories: filters.subcategories!.filter((k) => k !== subKey) }),
    })
  })
  if (filters.record_kind && filters.record_kind !== 'ALL') {
    activeChips.push({
      id: 'record-kind',
      label: filters.record_kind === 'ENTITY' ? 'Kind: Correlatable Entities' : 'Kind: Attributes & Custom',
      onRemove: () => patch({ record_kind: 'ALL' }),
    })
  }
  filters.evidence_ids?.forEach((evId) => {
    const label = evidenceOptions.find((o) => o.value === evId)?.label || evId.slice(0, 8)
    activeChips.push({
      id: `ev-${evId}`,
      label: `File: ${label}`,
      onRemove: () => patch({ evidence_ids: filters.evidence_ids!.filter((id) => id !== evId) }),
    })
  })
  filters.datasets?.forEach((ds) => {
    activeChips.push({
      id: `ds-${ds}`,
      label: `Dataset: ${ds}`,
      onRemove: () => patch({ datasets: filters.datasets!.filter((d) => d !== ds) }),
    })
  })
  if (filters.date_from || filters.date_to) {
    activeChips.push({
      id: 'date-range',
      label: `Dates: ${filters.date_from || '…'} → ${filters.date_to || '…'}`,
      onRemove: () => patch({ date_from: '', date_to: '' }),
    })
  }
  filters.validation_statuses?.forEach((v) => {
    activeChips.push({
      id: `val-${v}`,
      label: `Validation: ${v}`,
      onRemove: () => patch({ validation_statuses: filters.validation_statuses!.filter((x) => x !== v) }),
    })
  })
  filters.mapping_statuses?.forEach((m) => {
    activeChips.push({
      id: `map-${m}`,
      label: `Mapping: ${m}`,
      onRemove: () => patch({ mapping_statuses: filters.mapping_statuses!.filter((x) => x !== m) }),
    })
  })
  filters.extraction_methods?.forEach((em) => {
    activeChips.push({
      id: `ext-${em}`,
      label: `Method: ${em}`,
      onRemove: () => patch({ extraction_methods: filters.extraction_methods!.filter((x) => x !== em) }),
    })
  })
  if (filters.min_occurrences != null || filters.max_occurrences != null) {
    activeChips.push({
      id: 'occ-range',
      label: `Occurrences: ${filters.min_occurrences ?? 0}–${filters.max_occurrences ?? '∞'}`,
      onRemove: () => patch({ min_occurrences: undefined, max_occurrences: undefined }),
    })
  }
  if (filters.connectivity && filters.connectivity !== 'ALL') {
    activeChips.push({
      id: 'connectivity',
      label: `Connectivity: ${filters.connectivity}`,
      onRemove: () => patch({ connectivity: 'ALL' }),
    })
  }
  if (filters.match_mode === 'EXACT') {
    activeChips.push({
      id: 'match-mode',
      label: 'Match: Exact',
      onRemove: () => patch({ match_mode: 'PARTIAL' }),
    })
  }
  if (filters.num_min != null || filters.num_max != null) {
    activeChips.push({
      id: 'num-range',
      label: `Numeric: ${filters.num_min ?? '−∞'}–${filters.num_max ?? '∞'}`,
      onRemove: () => patch({ num_min: undefined, num_max: undefined }),
    })
  }
  if (filters.suspicious && filters.suspicious !== 'ALL') {
    activeChips.push({
      id: 'suspicious',
      label: `Findings: ${filters.suspicious}`,
      onRemove: () => patch({ suspicious: 'ALL' }),
    })
  }
  if (filters.search?.trim()) {
    activeChips.push({
      id: 'search',
      label: `Search: "${filters.search.trim()}"`,
      onRemove: () => patch({ search: '' }),
    })
  }

  const displayCounts = counts ?? facets?.counts ?? { entities: 0, attributes: 0, total: 0 }

  return (
    <div className="entity-filter-workspace">
      <div className="entity-filter-top-row">
        <div className="segmented-control" role="tablist" aria-label="Record kind">
          <button
            type="button"
            role="tab"
            aria-selected={(filters.record_kind || 'ALL') === 'ALL'}
            className={(filters.record_kind || 'ALL') === 'ALL' ? 'active' : ''}
            onClick={() => patch({ record_kind: 'ALL' })}
          >
            All ({displayCounts.total})
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={filters.record_kind === 'ENTITY'}
            className={filters.record_kind === 'ENTITY' ? 'active' : ''}
            onClick={() => patch({ record_kind: 'ENTITY' })}
          >
            Correlatable Entities ({displayCounts.entities})
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={filters.record_kind === 'ATTRIBUTE'}
            className={filters.record_kind === 'ATTRIBUTE' ? 'active' : ''}
            onClick={() => patch({ record_kind: 'ATTRIBUTE' })}
          >
            Attributes &amp; Custom ({displayCounts.attributes})
          </button>
        </div>

        <div className="entity-filter-dropdowns">
          <SearchableMultiSelect
            label="Primary Category"
            placeholder="All Parameters"
            options={categoryOptions}
            selected={filters.categories ?? []}
            onChange={(next) => {
              // Prune subcategories that no longer belong to selected categories
              const allowedCats = next.length
                ? (facets?.categories ?? []).filter((c) => next.includes(c.key))
                : facets?.categories ?? []
              const allowedSubs = new Set(allowedCats.flatMap((c) => c.subcategories.map((s) => s.key)))
              const prunedSubs = (filters.subcategories ?? []).filter((s) => allowedSubs.has(s))
              patch({ categories: next, subcategories: prunedSubs })
            }}
          />

          <SearchableMultiSelect
            label="Subcategory"
            placeholder={subcategoryOptions.length ? `All parameters (${subcategoryOptions.length})` : 'No parameters'}
            options={subcategoryOptions}
            selected={filters.subcategories ?? []}
            disabled={subcategoryOptions.length === 0}
            onChange={(next) => patch({ subcategories: next })}
          />

          <label className="search-field entity-explorer-search">
            <Search size={15} />
            <input
              aria-label="Search entities"
              placeholder="Search values, fields, attributes…"
              value={filters.search ?? ''}
              onChange={(e) => patch({ search: e.target.value })}
            />
          </label>

          <button
            type="button"
            className={`button button-secondary button-sm ${advancedOpen || activeAdvancedCount > 0 ? 'button-filter-active' : ''}`}
            aria-expanded={advancedOpen}
            onClick={() => setAdvancedOpen((prev) => !prev)}
          >
            <SlidersHorizontal size={14} />
            Advanced filters
            {activeAdvancedCount > 0 && <span className="multi-select-badge">{activeAdvancedCount}</span>}
          </button>
        </div>
      </div>

      {advancedOpen && (
        <div className="advanced-filter-panel" aria-label="Advanced entity filters">
          <div className="advanced-filter-grid">
            <div className="advanced-filter-cell">
              <SearchableMultiSelect
                label="Evidence file"
                placeholder="All evidence files"
                options={evidenceOptions}
                selected={filters.evidence_ids ?? []}
                onChange={(next) => patch({ evidence_ids: next })}
              />
            </div>

            <div className="advanced-filter-cell">
              <SearchableMultiSelect
                label="Dataset"
                placeholder="All datasets"
                options={datasetOptions}
                selected={filters.datasets ?? []}
                onChange={(next) => patch({ datasets: next })}
              />
            </div>

            <div className="advanced-filter-cell">
              <SearchableMultiSelect
                label="Validation status"
                placeholder="All validation states"
                options={validationOptions}
                selected={filters.validation_statuses ?? []}
                onChange={(next) => patch({ validation_statuses: next })}
              />
            </div>

            <div className="advanced-filter-cell">
              <SearchableMultiSelect
                label="Mapping status"
                placeholder="All mapping states"
                options={mappingOptions}
                selected={filters.mapping_statuses ?? []}
                onChange={(next) => patch({ mapping_statuses: next })}
              />
            </div>

            <div className="advanced-filter-cell">
              <SearchableMultiSelect
                label="Extraction method"
                placeholder="All methods"
                options={extractionOptions}
                selected={filters.extraction_methods ?? []}
                onChange={(next) => patch({ extraction_methods: next })}
              />
            </div>

            <label className="adv-input-label">
              <span>Date from</span>
              <input
                type="date"
                aria-label="Date from"
                value={filters.date_from ? filters.date_from.slice(0, 10) : ''}
                onChange={(e) => patch({ date_from: e.target.value ? `${e.target.value}T00:00:00Z` : '' })}
              />
            </label>

            <label className="adv-input-label">
              <span>Date to</span>
              <input
                type="date"
                aria-label="Date to"
                value={filters.date_to ? filters.date_to.slice(0, 10) : ''}
                onChange={(e) => patch({ date_to: e.target.value ? `${e.target.value}T23:59:59Z` : '' })}
              />
            </label>

            <div className="adv-range-group">
              <span>Occurrence count</span>
              <div>
                <input
                  type="number"
                  min="0"
                  aria-label="Min occurrences"
                  placeholder="Min"
                  value={filters.min_occurrences ?? ''}
                  onChange={(e) => patch({ min_occurrences: e.target.value === '' ? undefined : Number(e.target.value) })}
                />
                <span>–</span>
                <input
                  type="number"
                  min="0"
                  aria-label="Max occurrences"
                  placeholder="Max"
                  value={filters.max_occurrences ?? ''}
                  onChange={(e) => patch({ max_occurrences: e.target.value === '' ? undefined : Number(e.target.value) })}
                />
              </div>
            </div>

            <div className="adv-range-group">
              <span>Numeric range</span>
              <div>
                <input
                  type="number"
                  step="any"
                  aria-label="Numeric min"
                  placeholder="Min"
                  value={filters.num_min ?? ''}
                  onChange={(e) => patch({ num_min: e.target.value === '' ? undefined : Number(e.target.value) })}
                />
                <span>–</span>
                <input
                  type="number"
                  step="any"
                  aria-label="Numeric max"
                  placeholder="Max"
                  value={filters.num_max ?? ''}
                  onChange={(e) => patch({ num_max: e.target.value === '' ? undefined : Number(e.target.value) })}
                />
              </div>
            </div>

            <label className="adv-input-label">
              <span>Connectivity</span>
              <select
                aria-label="Filter connectivity"
                value={filters.connectivity || 'ALL'}
                onChange={(e) => patch({ connectivity: e.target.value as 'ALL' | 'CONNECTED' | 'ISOLATED' })}
              >
                <option value="ALL">All (Connected &amp; Isolated)</option>
                <option value="CONNECTED">Connected only</option>
                <option value="ISOLATED">Isolated only</option>
              </select>
            </label>

            <label className="adv-input-label">
              <span>Value matching</span>
              <select
                aria-label="Value match mode"
                value={filters.match_mode || 'PARTIAL'}
                onChange={(e) => patch({ match_mode: e.target.value as 'PARTIAL' | 'EXACT' })}
              >
                <option value="PARTIAL">Partial match</option>
                <option value="EXACT">Exact match</option>
              </select>
            </label>

            <label className="adv-input-label">
              <span>Suspicious findings</span>
              <select
                aria-label="Filter suspicious status"
                value={filters.suspicious || 'ALL'}
                onChange={(e) => patch({ suspicious: e.target.value as 'ALL' | 'SUSPICIOUS' | 'UNFLAGGED' })}
              >
                <option value="ALL">All parameters</option>
                <option value="SUSPICIOUS">Suspicious / flagged only</option>
                <option value="UNFLAGGED">Unflagged only</option>
              </select>
            </label>
          </div>
        </div>
      )}

      {activeChips.length > 0 && (
        <div className="active-filters-bar" aria-label="Active filters">
          <span className="active-filters-label"><Filter size={12} /> Active:</span>
          {activeChips.map((chip) => (
            <button
              key={chip.id}
              type="button"
              className="active-filter-chip"
              onClick={chip.onRemove}
              title={`Remove ${chip.label}`}
            >
              <span>{chip.label}</span>
              <X size={12} />
            </button>
          ))}
          <button
            type="button"
            className="text-action"
            onClick={() => onChange({ ...EMPTY_ENTITY_FILTERS, page_size: filters.page_size })}
          >
            Clear All
          </button>
        </div>
      )}
    </div>
  )
}
