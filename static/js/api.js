/**
 * API utilities for GPRO
 * Provides consistent API call handling with error management
 */

const API = {
    /**
     * Run a server op (see web/ops). Every data call the UI makes goes through here.
     * @param {string} name - The op name, e.g. 'update_part'
     * @param {object} params - The op's input
     * @param {object} options - signal: an AbortSignal that cancels the call
     *     (it then rejects with an error named 'AbortError')
     * @returns {Promise<object>} - The op's output
     */
    async op(name, params = {}, options = {}) {
        const result = await this.post(this.opUrl(name), params, options);
        return result.data;
    },

    /**
     * Build the URL for an op. With params, builds a GET link (read/output ops only).
     * @param {string} name - The op name
     * @param {object} params - Optional input to send as a query string
     * @returns {string} - The URL
     */
    opUrl(name, params = null) {
        const url = `/api/ops/${name}`;
        return params ? `${url}?${new URLSearchParams(params)}` : url;
    },

    /**
     * Make a POST request with JSON body
     * @param {string} url - The API endpoint
     * @param {object} data - The data to send
     * @param {object} options - signal: an AbortSignal that cancels the request
     * @returns {Promise<object>} - The response data
     */
    async post(url, data = {}, { signal } = {}) {
        try {
            const response = await fetch(url, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify(data),
                signal,
            });

            const result = await response.json();

            if (!response.ok) {
                const error = new Error(result.message || `HTTP error ${response.status}`);
                error.code = result.code;
                error.details = result.details;
                throw error;
            }

            return result;
        } catch (error) {
            // A cancelled request is not a failure
            if (error.name !== 'AbortError') console.error('API POST error:', error);
            throw error;
        }
    },

    /**
     * Make a GET request
     * @param {string} url - The API endpoint
     * @returns {Promise<object>} - The response data
     */
    async get(url) {
        try {
            const response = await fetch(url);
            const result = await response.json();

            if (!response.ok) {
                throw new Error(result.message || `HTTP error ${response.status}`);
            }

            return result;
        } catch (error) {
            console.error('API GET error:', error);
            throw error;
        }
    },

    /**
     * Get a piece of a page
     * @param {string} url - A page's URL that asks for a fragment
     * @returns {Promise<string>} - Its HTML
     */
    async html(url) {
        const response = await fetch(url);
        if (response.redirected) throw new Error('Reload the page and try again.');   // signed out
        const text = await response.text();
        if (!response.ok) throw new Error(response.status === 404 ? text : `HTTP error ${response.status}`);
        return text;
    },

    /**
     * Escape HTML to prevent XSS, for text or inside an attribute's quotes
     * @param {string} text - The text to escape
     * @returns {string} - The escaped text
     */
    escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML.replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    },

    /**
     * Download a file from a URL
     * @param {string} url - The download URL
     * @param {string} filename - Optional filename override
     */
    async download(url, filename = null) {
        try {
            const response = await fetch(url);

            if (!response.ok) {
                // Say why, if the server did
                let reason = `HTTP error ${response.status}`;
                try {
                    reason = (await response.json()).message || reason;
                } catch (e) {
                    // Not a JSON error response
                }
                throw new Error(`Download failed: ${reason}`);
            }

            const blob = await response.blob();

            // Get filename from Content-Disposition header if not provided
            if (!filename) {
                const contentDisposition = response.headers.get('Content-Disposition');
                if (contentDisposition) {
                    const match = contentDisposition.match(/filename="?([^";\n]+)"?/);
                    if (match) {
                        filename = match[1];
                    }
                }
            }

            // Create download link
            const downloadUrl = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = downloadUrl;
            a.download = filename || 'download';
            document.body.appendChild(a);
            a.click();
            window.URL.revokeObjectURL(downloadUrl);
            document.body.removeChild(a);
        } catch (error) {
            console.error('Download error:', error);
            throw error;
        }
    }
};

// A link with data-download downloads in place, so a failure is a notification
// instead of a page of raw error text
document.addEventListener('click', event => {
    const link = event.target.closest('a[data-download]');
    if (!link) return;
    event.preventDefault();
    API.download(link.href).catch(error => Notify.error(error.message));
});

// Make API available globally
window.API = API;
