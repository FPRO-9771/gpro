/**
 * Notifications for GPRO
 * The one way any page tells the user something happened: a toast that floats
 * over the page (and over open modals) without moving the layout.
 *
 *     Notify.success('Project saved');
 *     Notify.error('Failed to save: ' + error.message);
 *
 * Messages flashed by the server are shown through here too (see base.html).
 * Line breaks in a message are kept, so a short list can be one notification.
 *
 * It is also the one way to ask "are you sure?":
 *
 *     if (!await Notify.confirm('Remove this operation?', { confirmText: 'Remove', danger: true })) return;
 *
 * and, for a form that should ask before it is submitted:
 *
 *     <form method="POST" data-confirm="Delete this tool?" data-confirm-text="Delete"> ... </form>
 */

const Notify = {
    // How each kind looks and how long it stays. Hovering a toast pauses its timer.
    KINDS: {
        success: { icon: 'bi-check-circle-fill', delay: 4000 },
        info: { icon: 'bi-info-circle-fill', delay: 4000 },
        warning: { icon: 'bi-exclamation-triangle-fill', delay: 8000 },
        error: { icon: 'bi-x-octagon-fill', delay: 8000 }
    },

    success(message, options) { this.show(message, 'success', options); },
    info(message, options) { this.show(message, 'info', options); },
    warning(message, options) { this.show(message, 'warning', options); },
    error(message, options) { this.show(message, 'error', options); },

    /**
     * Show a notification
     * @param {string} message - The text to show
     * @param {string} kind - 'success', 'info', 'warning' or 'error' (anything else shows as info)
     * @param {object} options - href: a page of this site that a click on the message opens
     */
    show(message, kind = 'info', { href } = {}) {
        if (!(kind in this.KINDS)) kind = 'info';
        const { icon, delay } = this.KINDS[kind];
        const container = this.container();

        // Saying the same thing again replaces the earlier toast instead of stacking
        container.querySelectorAll('.toast').forEach(shown => {
            if (shown.dataset.kind === kind && shown.dataset.message === message) shown.remove();
        });

        const important = kind === 'error' || kind === 'warning';
        const toast = document.createElement('div');
        toast.className = `toast notify-toast notify-${kind}`;
        toast.dataset.kind = kind;
        toast.dataset.message = message;
        toast.setAttribute('role', important ? 'alert' : 'status');
        toast.setAttribute('aria-live', important ? 'assertive' : 'polite');
        toast.setAttribute('aria-atomic', 'true');
        toast.innerHTML = `
            <div class="d-flex">
                <div class="toast-body d-flex gap-2">
                    <i class="bi ${icon} notify-icon"></i>
                    <span class="notify-message"></span>
                </div>
                <button type="button" class="btn-close me-2 m-auto" data-bs-dismiss="toast" aria-label="Close"></button>
            </div>
        `;
        toast.querySelector('.notify-message').textContent = message;
        if (href) {
            const link = document.createElement('a');
            link.href = href;
            link.className = 'notify-link stretched-link';
            link.setAttribute('aria-label', 'Open');
            toast.querySelector('.toast-body').classList.add('position-relative');
            toast.querySelector('.toast-body').append(link);
        }

        container.appendChild(toast);
        toast.addEventListener('hidden.bs.toast', () => toast.remove());
        new bootstrap.Toast(toast, { delay }).show();
    },

    /**
     * Ask the user to confirm something, in a modal
     * @param {string} message - The question, and what will be lost if that is not obvious
     * @param {object} options - confirmText: label of the confirm button (default 'OK');
     *                           danger: true if confirming deletes or discards something
     * @returns {Promise<boolean>} - true if confirmed, false if cancelled or dismissed
     */
    confirm(message, { confirmText = 'OK', danger = false } = {}) {
        const modal = this.confirmModal();
        const confirmButton = modal.querySelector('[data-role="confirm"]');
        modal.querySelector('[data-role="message"]').textContent = message;
        confirmButton.textContent = confirmText;
        confirmButton.className = `btn ${danger ? 'btn-danger' : 'btn-primary'}`;

        return new Promise(resolve => {
            let confirmed = false;
            const onConfirm = () => {
                confirmed = true;
                bootstrap.Modal.getInstance(modal).hide();
            };
            confirmButton.addEventListener('click', onConfirm);
            // Destructive questions start on Cancel, so Enter can't delete by accident
            modal.addEventListener('shown.bs.modal', () => {
                (danger ? modal.querySelector('[data-role="cancel"]') : confirmButton).focus();
            }, { once: true });
            modal.addEventListener('hidden.bs.modal', () => {
                confirmButton.removeEventListener('click', onConfirm);
                resolve(confirmed);
            }, { once: true });
            bootstrap.Modal.getOrCreateInstance(modal).show();
        });
    },

    /** The single confirm modal, created the first time it is needed. */
    confirmModal() {
        let modal = document.getElementById('notifyConfirm');
        if (!modal) {
            modal = document.createElement('div');
            modal.id = 'notifyConfirm';
            modal.className = 'modal fade';
            modal.tabIndex = -1;
            modal.innerHTML = `
                <div class="modal-dialog modal-dialog-centered">
                    <div class="modal-content">
                        <div class="modal-body notify-message" data-role="message"></div>
                        <div class="modal-footer">
                            <button type="button" class="btn btn-secondary" data-role="cancel" data-bs-dismiss="modal">Cancel</button>
                            <button type="button" data-role="confirm"></button>
                        </div>
                    </div>
                </div>
            `;
            document.body.appendChild(modal);
        }
        return modal;
    },

    /** The single element all toasts live in, created the first time it is needed. */
    container() {
        let container = document.getElementById('notifyContainer');
        if (!container) {
            container = document.createElement('div');
            container.id = 'notifyContainer';
            container.className = 'toast-container notify-container';
            document.body.appendChild(container);
        }
        return container;
    }
};

// A form with data-confirm asks before it is submitted
document.addEventListener('submit', async event => {
    const form = event.target;
    if (!form.dataset.confirm) return;
    event.preventDefault();
    const confirmed = await Notify.confirm(form.dataset.confirm, {
        confirmText: form.dataset.confirmText || 'OK',
        danger: form.dataset.confirmDanger !== 'false'
    });
    if (confirmed) form.submit();  // form.submit() does not fire this event again
});

// Make Notify available globally
window.Notify = Notify;
