/**
 * The Onshape button on the part screen (templates/part/_onshape.html): checks
 * the saved part, asks which document to put it in, uploads it, updates it, and unlinks it.
 *
 * What stops an upload is about Onshape only, so it is shown here and nowhere
 * else on the screen: the part may be perfectly good to cut.
 */

class PartOnshape {
    /** @param {PartEditor} editor - For the part, and to save it first */
    constructor(editor) {
        this.editor = editor;
        this.body = document.getElementById('onshapeBody');
        this.confirm = document.getElementById('onshapeConfirm');
        this.document = null;    // The one chosen: {id, name}
        this.folder = null;      // The one shown: {id, name}; its id is empty at the top

        document.getElementById('onshapeUpload')?.addEventListener('click', () => this.start());
        document.getElementById('onshapeUnlink')?.addEventListener('click', () => this.unlink());
        document.getElementById('onshapeUpdate')?.addEventListener('click', () => this.startUpdate());
        this.confirm.addEventListener('click', () => (this.updating ? this.update() : this.upload()));
        this.body.addEventListener('click', event => {
            const folder = event.target.closest('[data-folder]');
            const chosen = event.target.closest('[data-document]');
            if (folder) this.browse(folder.dataset.folder || null);
            if (chosen) this.choose(chosen);
            if (event.target.closest('[data-new-document]')) this.nameNew();
        });
        // Going back to the name box un-chooses a document clicked since
        ['focusin', 'input'].forEach(type => this.body.addEventListener(type, event => {
            if (event.target.id === 'onshapeNewName') this.unchoose();
        }));
        this.body.addEventListener('submit', event => {     // Enter in the name box
            event.preventDefault();
            if (!this.confirm.disabled) this.upload();
        });
    }

    get params() {
        return { part_id: this.editor.part.id };
    }

    /** Check the saved part, then show what to fix or where to put it. */
    async start() {
        if (!await this.editor.savedFirst()) return;
        try {
            const check = await API.op('check_onshape_upload', this.params);
            this.document = null;
            this.updating = false;
            this.confirm.hidden = !check.can_upload;
            if (check.can_upload) {
                const allowance = await API.op('get_onshape_allowance');
                this.warnings = this.list(check.problems, 'warning', 'Worth checking first')
                    + this.cost(check.calls, allowance);
                await this.browse(null);
            } else {
                this.showRefused(check);
            }
            this.show();
        } catch (error) {
            Notify.error(error.message);
        }
    }

    list(problems, kind, title) {
        if (!problems.length) return '';
        return `<div class="alert alert-${kind}"><strong>${title}</strong><ul class="mb-0 ps-3">
            ${problems.map(problem => `<li>${API.escapeHtml(problem.message)}</li>`).join('')}</ul></div>`;
    }

    showRefused(check) {
        this.body.innerHTML = this.list(
            check.problems.filter(problem => problem.severity === 'error'), 'danger',
            "This part can't go to Onshape as it is") + `
            <p class="text-muted small mb-0">This is only about Onshape. It doesn't stop you
                downloading G-code.</p>`;
    }

    show() {
        bootstrap.Modal.getOrCreateInstance(document.getElementById('onshapeModal')).show();
    }

    /** What it uses, and what there is. */
    cost(calls, { left, left_today: today }, more = ', one more in a new document') {
        const short = today !== null && calls > today;
        const have = today === null ? `The team has about ${left.toLocaleString('en-US')} left this year`
            : `You have ${today} left today`;
        return `<p class="small ${short ? 'text-danger' : 'text-muted'}">Uses ${calls} Onshape calls${more}.
            ${have}.${short ? ' Ask a mentor to do it, or try again tomorrow.' : ''}</p>`;
    }

    // --- Choosing a document ---

    /** Show a folder of FPro's documents, from GPRO's saved copy. */
    async browse(folderId) {
        const listing = await API.op('browse_onshape', folderId ? { folder_id: folderId } : {})
            .catch(error => { Notify.error(error.message); return null; });
        if (!listing) return;
        this.document = null;
        this.folder = listing.trail.at(-1) || { id: '', name: 'FPro' };

        const row = (attribute, item, icon) => `
            <button type="button" class="list-group-item list-group-item-action" ${attribute}="${API.escapeHtml(item.id)}">
                <i class="bi ${icon}"></i> <span>${API.escapeHtml(item.name)}</span>
            </button>`;
        const rows = listing.folders.map(folder => row('data-folder', folder, 'bi-folder')).join('')
            + listing.documents.map(item => row('data-document', item, 'bi-file-earmark')).join('');
        const trail = [{ id: '', name: 'FPro' }, ...listing.trail].map((folder, index, all) => (
            index === all.length - 1
                ? `<li class="breadcrumb-item active" aria-current="page">${API.escapeHtml(folder.name)}</li>`
                : `<li class="breadcrumb-item"><button type="button" class="btn btn-link p-0 align-baseline"
                    data-folder="${API.escapeHtml(folder.id)}">${API.escapeHtml(folder.name)}</button></li>`)).join('');
        const newRow = `
            <button type="button" class="list-group-item list-group-item-action" data-new-document>
                <i class="bi bi-file-earmark-plus"></i> New document here
            </button>`;
        this.body.innerHTML = `${this.warnings}
            <p>Choose the document to put it in. The part gets a new tab there.</p>
            <nav aria-label="Folders"><ol class="breadcrumb mb-2">${trail}</ol></nav>
            <div class="list-group">${newRow}${rows}</div>
            <p class="text-muted small mt-3 mb-0">Not listed? A mentor can refresh the folders in the
                <a href="/onshape/">In Onshape tab</a> of the Parts page.</p>`;
        this.showConfirm();
    }

    /** Turn the "New document here" row into a box for its name. */
    nameNew() {
        const form = document.createElement('form');
        form.className = 'list-group-item';
        form.innerHTML = `
            <label class="form-label" for="onshapeNewName">Name of the new document in ${API.escapeHtml(this.folder.name)}</label>
            <input type="text" class="form-control" id="onshapeNewName" maxlength="200" autocomplete="off">
            <div class="form-text">Best for a new robot or mechanism. Parts that go together are easier to
                assemble in one document.</div>`;
        this.body.querySelector('[data-new-document]').replaceWith(form);
        const name = form.querySelector('input');
        name.value = this.editor.part.name;
        name.select();
        name.focus();
        this.unchoose();
    }

    /** The name typed for a new document, or null if none is being named. */
    get newName() {
        const box = document.getElementById('onshapeNewName');
        return box && !this.document ? box.value.trim() : null;
    }

    choose(row) {
        this.document = { id: row.dataset.document, name: row.querySelector('span').textContent };
        this.body.querySelectorAll('[data-document]').forEach(
            other => other.classList.toggle('active', other === row));
        this.showConfirm();
    }

    unchoose() {
        this.document = null;
        this.body.querySelectorAll('[data-document]').forEach(row => row.classList.remove('active'));
        this.showConfirm();
    }

    showConfirm() {
        const naming = this.newName !== null;
        this.confirm.disabled = !this.document && !this.newName;
        this.confirm.textContent = this.document ? `Upload to ${this.document.name}`
            : naming ? 'Create and upload' : 'Upload';
    }

    // --- Updating a part that is there already ---

    /** Show what sending the saved part again would change. */
    async startUpdate() {
        if (!await this.editor.savedFirst()) return;
        try {
            const [check, allowance] = await Promise.all([
                API.op('check_onshape_update', this.params), API.op('get_onshape_allowance')]);
            const { state, changes } = check.link;
            const nothing = state === 'current' && check.calls !== null;
            this.updating = true;
            // Said in the window: GPRO can't see what was changed in a part sent before it kept track
            this.overwrite = check.calls === null ? ['changes GPRO cannot see'] : [];
            document.getElementById('onshapeTitle').textContent = 'Update in Onshape';
            this.confirm.hidden = !check.can_update || nothing;
            this.confirm.disabled = false;
            this.confirm.textContent = 'Update';
            if (!check.can_update) {
                this.showRefused(check);
            } else if (nothing) {
                this.body.innerHTML = '<p class="mb-0">Onshape has this part as it is now. There is nothing to update.</p>';
            } else {
                const what = changes.length
                    ? `<p class="mb-1">What will change:</p><ul>${changes.map(text => `<li>${API.escapeHtml(text)}</li>`).join('')}</ul>`
                    : '<p>GPRO will compare the part with what is in Onshape, and change what differs.</p>';
                const warnings = [...check.problems, ...check.warnings.map(message => ({ message }))];
                this.body.innerHTML = this.list(warnings, 'warning', 'Worth checking first') + what + `
                    <p>The same part in Onshape is changed, so assemblies in its document follow.</p>`
                    + (check.calls === null ? '' : this.cost(check.calls, allowance, ''));
            }
            this.show();
        } catch (error) {
            Notify.error(error.message);
        }
    }

    async update() {
        const result = await this.working('Updating...', () => API.op(
            'update_onshape_part', { ...this.params, overwrite: this.overwrite }));
        if (!result) return;
        if (!result.edited.length) {
            window.location.reload();
            return;
        }
        this.overwrite = result.edited;
        this.confirm.textContent = 'Undo those and update';
        this.body.innerHTML = `<div class="alert alert-warning mb-0"><strong>Someone has changed this part in Onshape</strong>
            since GPRO sent it: ${result.edited.map(name => API.escapeHtml(name)).join(', ')}. Nothing has been updated.
            To see, ${this.withLinks(result.link.url)}. Updating now would undo those changes. Steps people added
            after them, such as a fillet, are kept.</div>`;
    }

    // --- Uploading and unlinking ---

    async upload() {
        const where = this.document ? { document_id: this.document.id }
            : { new_document: { name: this.newName, folder_id: this.folder.id || null } };
        if (await this.working('Uploading...', () => API.op(
            'upload_part_to_onshape', { ...this.params, ...where }))) window.location.reload();
    }

    /** Do something in Onshape with the window held open. Returns its answer, or null if it failed. */
    async working(label, action) {
        const modal = document.getElementById('onshapeModal');
        const buttons = modal.querySelectorAll('button, input');
        const stay = event => event.preventDefault();   // Leaving would hide how it went
        const free = () => {
            modal.removeEventListener('hide.bs.modal', stay);
            buttons.forEach(button => { button.disabled = false; });
        };
        buttons.forEach(button => { button.disabled = true; });
        modal.addEventListener('hide.bs.modal', stay);
        this.confirm.innerHTML = `<span class="spinner-border spinner-border-sm"></span> ${label}`;
        try {
            const result = await action();
            free();
            return result;
        } catch (error) {
            // Kept on the page, not in a toast: it may name something to delete
            free();
            this.body.innerHTML = `<div class="alert alert-danger mb-0">${this.withLinks(error.message)}</div>`;
            this.confirm.hidden = true;
            return null;
        }
    }

    /** A message as HTML, with any Onshape address in it as a link. */
    withLinks(message) {
        return API.escapeHtml(message).replace(/https:\/\/cad\.onshape\.com\/[\w/]+/g,
            url => `<a href="${url}" target="_blank" rel="noopener">open it in Onshape</a>`);
    }

    async unlink() {
        const confirmed = await Notify.confirm(
            'Forget which Onshape part this is? Nothing in Onshape changes, and the part can then be '
            + 'uploaded again.', { confirmText: 'Unlink' });
        if (!confirmed) return;
        try {
            await API.op('unlink_onshape_part', this.params);
            window.location.reload();
        } catch (error) {
            Notify.error(error.message);
        }
    }
}

// After part-editor.js, which makes partEditor when the page loads
document.addEventListener('DOMContentLoaded', () => new PartOnshape(partEditor));
