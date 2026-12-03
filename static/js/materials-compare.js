/**
 * Compare Materials Controller
 * One editable table of every material's cutting parameters.
 *
 * The table's shape (tool types, their parameter columns and tools) and its
 * values all come from the get_cutting_params_table op, so nothing about the
 * parameters is defined here. Saving sends only the changed values through
 * the update_cutting_params op, which returns the same table again.
 */

// Dot colours for base materials, assigned in the order they appear
const BASE_MATERIAL_COLORS = ['#8a94a3', '#5aa6c9', '#c9a87c', '#5a8a6e', '#a85a6e'];

class MaterialsCompare {
    constructor(table) {
        this.unsaved = new UnsavedChanges();

        // What is on screen; kept when the data is reloaded after a save
        this.view = {
            toolType: table.tool_types[0].key,
            groupBy: 'tool',        // 'tool' or 'material'
            baseMaterial: 'all',
            flagOdd: true,
            collapsed: new Set()
        };

        this.bindEvents();
        this.load(table);
    }

    // --- Data ---

    /** Take a table from the server as the new saved state. */
    load(table) {
        this.table = table;
        this.saved = {};
        table.materials.forEach(m => { this.saved[m.id] = m.gcode_standards; });
        this.current = JSON.parse(JSON.stringify(this.saved));
        this.serverErrors = {};

        this.baseMaterials = [...new Set(table.materials.map(m => m.base_material))];
        this.unsaved.setOriginal([]);
        this.render();
    }

    toolType(key = this.view.toolType) {
        return this.table.tool_types.find(t => t.key === key);
    }

    static valueIn(standards, materialId, toolTypeKey, size, param) {
        return standards[materialId]?.[toolTypeKey]?.[size]?.[param];
    }

    currentValue(materialId, toolTypeKey, size, param) {
        return MaterialsCompare.valueIn(this.current, materialId, toolTypeKey, size, param);
    }

    static cellKey(materialId, toolTypeKey, size, param) {
        return [materialId, toolTypeKey, size, param].join('|');
    }

    /** Set or clear (value undefined) one parameter in the current data. */
    setValue(materialId, toolTypeKey, size, param, value) {
        const bySize = ((this.current[materialId] ??= {})[toolTypeKey] ??= {});
        const row = (bySize[size] ??= {});
        if (value === undefined) {
            delete row[param];
        } else {
            row[param] = value;
        }
        delete this.serverErrors[MaterialsCompare.cellKey(materialId, toolTypeKey, size, param)];
        this.unsaved.update(this.changes());
    }

    /** Every (material, tool type, tool) pair in the table. */
    *rows() {
        for (const material of this.table.materials) {
            for (const toolType of this.table.tool_types) {
                for (const tool of toolType.tools) {
                    yield { material, toolType, tool };
                }
            }
        }
    }

    /**
     * Everything the page shows about one row, worked out from the data alone:
     * per parameter its value, whether it is edited, what is wrong with it and
     * whether it differs from similar materials; plus the pass count.
     */
    rowState({ material, toolType, tool }) {
        const args = [material.id, toolType.key, tool.size];
        const values = toolType.params.map(p => this.currentValue(...args, p.name));
        const filled = values.filter(v => v !== undefined).length;
        const incomplete = filled > 0 && filled < values.length;

        const cells = toolType.params.map((param, i) => {
            const value = values[i];
            let problem = this.serverErrors[MaterialsCompare.cellKey(...args, param.name)] || null;
            if (value !== undefined && value <= 0) {
                problem = 'Must be greater than 0';
            } else if (value === undefined && incomplete) {
                problem = 'Set every value in this row, or clear them all';
            }

            const peers = this.table.materials
                .filter(m => m.base_material === material.base_material && m.id !== material.id)
                .map(m => ({ name: m.display_name, value: this.currentValue(m.id, toolType.key, tool.size, param.name) }))
                .filter(peer => peer.value !== undefined);

            return {
                param,
                value,
                problem,
                dirty: value !== MaterialsCompare.valueIn(this.saved, ...args, param.name),
                odd: value !== undefined && peers.length > 0 && peers.every(peer => peer.value !== value),
                peers
            };
        });

        // Same sum as calculate_num_passes in src/utils/multipass.py, on the depth the server worked out
        const depth = material.cut_depths[toolType.key]?.[tool.size];
        const depthPerStep = this.currentValue(...args, toolType.depth_param);
        const steps = depth && depthPerStep > 0 ? Math.max(1, Math.ceil(depth / depthPerStep)) : null;

        return { cells, filled, depth, depthPerStep, steps };
    }

    /** The edits to send to the server: one entry per changed parameter. */
    changes() {
        const changes = [];
        for (const row of this.rows()) {
            for (const cell of this.rowState(row).cells) {
                if (cell.dirty) {
                    changes.push({
                        material_id: row.material.id,
                        tool_type: row.toolType.key,
                        size: row.tool.size,
                        param: cell.param.name,
                        value: cell.value === undefined ? null : cell.value
                    });
                }
            }
        }
        return changes;
    }

    /** Per tool type: how many values are edited and how many have a problem. */
    countsByToolType() {
        const counts = {};
        this.table.tool_types.forEach(t => { counts[t.key] = { dirty: 0, problems: 0 }; });
        for (const row of this.rows()) {
            for (const cell of this.rowState(row).cells) {
                if (cell.dirty) counts[row.toolType.key].dirty++;
                if (cell.problem) counts[row.toolType.key].problems++;
            }
        }
        return counts;
    }

    // --- Rendering ---

    static formatNumber(n) {
        return n.toLocaleString('en-US', { maximumFractionDigits: 4 });
    }

    static plural(word, count) {
        if (count === 1) return word;
        return word.endsWith('s') ? `${word}es` : `${word}s`;
    }

    static titleCase(text) {
        return text.charAt(0).toUpperCase() + text.slice(1);
    }

    baseChip(baseMaterial) {
        const color = BASE_MATERIAL_COLORS[this.baseMaterials.indexOf(baseMaterial) % BASE_MATERIAL_COLORS.length];
        return `<span class="base-chip" style="background: ${color};" title="${API.escapeHtml(baseMaterial)}"></span>`;
    }

    visibleMaterials() {
        const base = this.view.baseMaterial;
        return this.table.materials.filter(m => base === 'all' || m.base_material === base);
    }

    /** The groups to draw: one per tool, or one per material. */
    groups() {
        const toolType = this.toolType();
        const materials = this.visibleMaterials();

        const materialLabel = m => `${this.baseChip(m.base_material)}<a href="/settings/materials/${encodeURIComponent(m.id)}/edit" title="Open this material">${API.escapeHtml(m.display_name)}</a>`;
        const toolLabel = t => `<strong>${API.escapeHtml(t.size)}"</strong> <span class="text-muted small">${API.escapeHtml(t.description)}</span>`;

        if (this.view.groupBy === 'tool') {
            return toolType.tools.map(tool => ({
                id: tool.size,
                title: `<span class="group-title">${API.escapeHtml(tool.size)}"</span> <span class="text-muted small ms-2">${API.escapeHtml(tool.description)}</span>`,
                rows: materials.map(material => ({ material, toolType, tool, label: materialLabel(material) }))
            }));
        }
        return materials.map(material => ({
            id: material.id,
            title: `${this.baseChip(material.base_material)}<span class="group-title">${API.escapeHtml(material.display_name)}</span>`,
            rows: toolType.tools.map(tool => ({ material, toolType, tool, label: toolLabel(tool) }))
        }));
    }

    /** Draw the whole table. Called when the data or the view changes, not while typing. */
    render() {
        const toolType = this.toolType();
        const groups = this.groups();

        document.getElementById('compareHead').innerHTML = `
            <tr>
                <th class="col-label">${this.view.groupBy === 'tool' ? 'Tool size / material' : 'Material / tool size'}</th>
                ${toolType.params.map(p => `<th>${API.escapeHtml(p.label)} <small>(${API.escapeHtml(p.unit)})</small></th>`).join('')}
                <th class="col-derived">${MaterialsCompare.titleCase(MaterialsCompare.plural(toolType.step, 2))}</th>
            </tr>`;

        this.rowsOnScreen = [];
        let html = '';
        groups.forEach(group => {
            const collapsed = this.view.collapsed.has(group.id);
            html += `
                <tr class="group-row ${collapsed ? 'collapsed' : ''}" data-group="${API.escapeHtml(group.id)}">
                    <td>
                        <i class="bi bi-chevron-down chevron"></i>${group.title}
                        <span class="ms-2" data-role="group-badge"></span>
                    </td>
                    ${toolType.params.map(p => `<td class="group-range text-end pe-3" data-role="group-range" data-param="${p.name}"></td>`).join('')}
                    <td></td>
                </tr>`;
            group.rows.forEach(row => {
                const index = this.rowsOnScreen.push(row) - 1;
                html += `
                <tr class="child-row" data-group="${API.escapeHtml(group.id)}" data-row="${index}" ${collapsed ? 'hidden' : ''}>
                    <td>${row.label}</td>
                    ${toolType.params.map(p => {
                        const value = this.currentValue(row.material.id, toolType.key, row.tool.size, p.name);
                        return `<td><input type="number" step="${p.integer ? 1 : 'any'}" class="form-control form-control-sm"
                                           data-param="${p.name}" value="${value === undefined ? '' : value}" placeholder="&mdash;"></td>`;
                    }).join('')}
                    <td class="derived" data-role="derived"></td>
                </tr>`;
            });
        });

        if (!toolType.tools.length) {
            html = `<tr><td colspan="${toolType.params.length + 2}" class="text-muted py-4">
                        No ${API.escapeHtml(toolType.label.toLowerCase())} configured. <a href="/settings/tools">Add tools first.</a>
                    </td></tr>`;
        }

        document.getElementById('compareBody').innerHTML = html;
        this.renderControls();
        this.decorate();
    }

    renderControls() {
        document.getElementById('compareBaseFilter').innerHTML = ['all', ...this.baseMaterials].map(base => `
            <button type="button" class="btn btn-outline-secondary ${base === this.view.baseMaterial ? 'active' : ''}"
                    data-base="${API.escapeHtml(base)}">${API.escapeHtml(MaterialsCompare.titleCase(base))}</button>`).join('');

        document.querySelectorAll('#compareGroupBy button').forEach(button => {
            button.classList.toggle('active', button.dataset.groupBy === this.view.groupBy);
        });
    }

    /**
     * Update everything that depends on the values, in place: cell states,
     * pass counts, group summaries and tab badges. Runs on every keystroke,
     * and leaves the inputs alone so the one being typed in keeps focus.
     */
    decorate() {
        const toolType = this.toolType();
        const body = document.getElementById('compareBody');
        const groupValues = {};  // group id -> param name -> values
        const groupUnset = {};   // group id -> [unset rows, rows]

        body.querySelectorAll('tr.child-row').forEach(tr => {
            const row = this.rowsOnScreen[tr.dataset.row];
            const state = this.rowState(row);
            const group = tr.dataset.group;
            const unset = (groupUnset[group] ??= [0, 0]);
            unset[1]++;
            if (state.filled === 0) unset[0]++;

            state.cells.forEach(cell => {
                const input = tr.querySelector(`input[data-param="${cell.param.name}"]`);
                const odd = this.view.flagOdd && cell.odd;
                input.classList.toggle('cell-missing', cell.value === undefined);
                input.classList.toggle('cell-dirty', cell.dirty);
                input.classList.toggle('cell-odd', odd && !cell.problem);
                input.classList.toggle('is-invalid', Boolean(cell.problem));
                input.title = cell.problem
                    || (odd ? cell.peers.map(p => `${p.name}: ${MaterialsCompare.formatNumber(p.value)}`).join('\n') : '');
                if (cell.value !== undefined) {
                    ((groupValues[group] ??= {})[cell.param.name] ??= []).push(cell.value);
                }
            });

            tr.classList.toggle('is-unset', state.filled === 0);
            const derived = tr.querySelector('[data-role="derived"]');
            if (state.filled === 0) {
                derived.innerHTML = '<span class="badge text-bg-light border">not set</span>';
                derived.title = '';
            } else if (state.steps) {
                const extra = toolType.depth_param === 'pecking_depth' ? 'drill tip' : 'cut-through buffer';
                const assumed = row.material.depth_known ? '' : ' Thickness is not set for this material, so a default is assumed.';
                derived.innerHTML = `${state.steps} ${MaterialsCompare.plural(toolType.step, state.steps)}`
                    + (row.material.depth_known ? '' : ' <i class="bi bi-exclamation-triangle text-warning"></i>');
                derived.title = `${MaterialsCompare.formatNumber(state.depth)}" deep (material plus ${extra}) at `
                    + `${MaterialsCompare.formatNumber(state.depthPerStep)}" per ${toolType.step}.${assumed}`;
            } else {
                derived.textContent = '';
                derived.title = '';
            }
        });

        body.querySelectorAll('tr.group-row').forEach(groupRow => {
            const group = groupRow.dataset.group;
            groupRow.querySelectorAll('[data-role="group-range"]').forEach(td => {
                const values = groupValues[group]?.[td.dataset.param] || [];
                const low = Math.min(...values), high = Math.max(...values);
                td.textContent = !values.length ? ''
                    : low === high ? MaterialsCompare.formatNumber(low)
                    : `${MaterialsCompare.formatNumber(low)} – ${MaterialsCompare.formatNumber(high)}`;
            });
            const [unset, total] = groupUnset[group] || [0, 0];
            groupRow.querySelector('[data-role="group-badge"]').innerHTML = unset
                ? `<span class="badge text-bg-warning">${unset} of ${total} not set</span>` : '';
        });

        this.renderTabs();
    }

    /** Tabs, each showing how many of its values are edited or need fixing. */
    renderTabs() {
        const counts = this.countsByToolType();
        document.getElementById('compareTabs').innerHTML = this.table.tool_types.map(t => {
            const { dirty, problems } = counts[t.key];
            const badge = problems ? `<span class="badge text-bg-danger ms-1" title="Values to fix">${problems}</span>`
                : dirty ? `<span class="badge text-bg-primary ms-1" title="Unsaved changes">${dirty}</span>` : '';
            return `
                <li class="nav-item">
                    <button class="nav-link ${t.key === this.view.toolType ? 'active' : ''}" data-tool-type="${t.key}" type="button">
                        ${API.escapeHtml(t.label)}${badge}
                    </button>
                </li>`;
        }).join('');
    }

    // --- Events ---

    bindEvents() {
        const on = (id, type, handler) => document.getElementById(id).addEventListener(type, handler);

        on('compareTabs', 'click', e => {
            const button = e.target.closest('[data-tool-type]');
            if (!button) return;
            this.view.toolType = button.dataset.toolType;
            this.view.collapsed.clear();
            this.render();
        });

        on('compareGroupBy', 'click', e => {
            const button = e.target.closest('[data-group-by]');
            if (!button) return;
            this.view.groupBy = button.dataset.groupBy;
            this.view.collapsed.clear();
            this.render();
        });

        on('compareBaseFilter', 'click', e => {
            const button = e.target.closest('[data-base]');
            if (!button) return;
            this.view.baseMaterial = button.dataset.base;
            this.render();
        });

        on('compareFlagOdd', 'change', e => {
            this.view.flagOdd = e.target.checked;
            this.decorate();
        });

        on('compareExpandAll', 'click', () => {
            this.view.collapsed.clear();
            this.render();
        });

        on('compareCollapseAll', 'click', () => {
            this.groups().forEach(group => this.view.collapsed.add(group.id));
            this.render();
        });

        on('compareBody', 'click', e => {
            const groupRow = e.target.closest('tr.group-row');
            if (!groupRow) return;
            const id = groupRow.dataset.group;
            if (!this.view.collapsed.delete(id)) this.view.collapsed.add(id);
            this.render();
        });

        on('compareBody', 'input', e => {
            const input = e.target.closest('input[data-param]');
            if (!input) return;
            const row = this.rowsOnScreen[input.closest('tr').dataset.row];
            const number = parseFloat(input.value);
            this.setValue(row.material.id, row.toolType.key, row.tool.size, input.dataset.param,
                          Number.isFinite(number) ? number : undefined);
            this.decorate();
        });
    }

    // --- Save / Discard ---

    async save() {
        const counts = Object.values(this.countsByToolType());
        const problems = counts.reduce((sum, c) => sum + c.problems, 0);
        if (problems) {
            Notify.error(`Fix the ${problems} highlighted ${MaterialsCompare.plural('value', problems)} before saving`);
            return;
        }

        const changes = this.changes();
        if (!changes.length) return;

        try {
            const table = await API.op('update_cutting_params', { changes });
            this.load(table);
            Notify.success(`${changes.length} ${MaterialsCompare.plural('change', changes.length)} saved`);
        } catch (error) {
            this.showServerErrors(error, changes);
        }
    }

    /** Mark the values the server rejected. Its error details name them as "changes.<index>". */
    showServerErrors(error, changes) {
        let marked = 0;
        (error.details || []).forEach(detail => {
            const change = changes[(detail.field || '').split('.')[1]];
            if (!change) return;
            this.serverErrors[MaterialsCompare.cellKey(change.material_id, change.tool_type, change.size, change.param)] = detail.message;
            marked++;
        });
        this.decorate();
        Notify.error(marked ? `Nothing was saved: ${marked} ${MaterialsCompare.plural('value', marked)} rejected (highlighted)`
                             : 'Failed to save: ' + error.message);
    }

    async discard() {
        if (!await Notify.confirm('Discard all unsaved changes?', { confirmText: 'Discard', danger: true })) return;
        this.load(this.table);
    }
}

// Initialize when page loads
let materialsCompare;
document.addEventListener('DOMContentLoaded', () => {
    materialsCompare = new MaterialsCompare(CUTTING_PARAMS_TABLE);
});
