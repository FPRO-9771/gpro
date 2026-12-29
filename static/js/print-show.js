/**
 * How a 3D print is shown, the same wherever it is: the time, the progress bar, the picture.
 */
const PrintShow = {
    /** 65 is "1 h 5 min". */
    minutes(count) {
        return count >= 60 ? `${Math.floor(count / 60)} h ${count % 60} min` : `${count} min`;
    },

    /** Fill in a Bootstrap .progress element. */
    bar(element, percent) {
        element.setAttribute('aria-valuenow', percent);
        element.firstElementChild.style.width = `${percent}%`;
        element.firstElementChild.textContent = percent > 12 ? `${percent}%` : '';
    },

    /**
     * Tick off the steps of a print, then show the bar for the printing (templates/print/_steps.html).
     * With no stage, which a printer doesn't always give, there is only the bar.
     */
    progress(element, { stage, percent, done = false }) {
        const steps = element.querySelector('[data-is=steps]');
        const bar = element.querySelector('[data-is=bar]');
        const items = [...steps.children];
        const at = done ? items.length : items.findIndex((item) => item.dataset.stage === stage);
        steps.hidden = at < 0;
        items.forEach((item, index) => {
            item.className = index < at ? 'done' : (index === at ? 'now' : '');
            if (index === at) item.setAttribute('aria-current', 'step');
            else item.removeAttribute('aria-current');
        });
        bar.hidden = !done && at >= 0 && stage !== 'print';
        this.bar(bar, done ? 100 : (percent || 0));
    },

    /** What is wrong and what to do (templates/print/_problem.html), or nothing. */
    problem(element, { problem, fix, code, urgent }) {
        const box = element.querySelector('[data-is=trouble]');
        const part = (name) => box.querySelector(`[data-is=${name}]`);
        box.hidden = !problem;
        box.classList.toggle('urgent', Boolean(urgent));
        // Only what has changed, or a screen reader would say it all every few seconds
        const say = (name, words) => { if (part(name).textContent !== words) part(name).textContent = words; };
        say('what', problem || '');
        say('fix', fix || '');
        say('code', code ? `Bambu's code: ${code}` : '');
        part('code').hidden = !code;
    },

    /** "Layer 10 of 84. About 8 min left", as much of it as is known. */
    left({ stage, layer, layers, minutes_left: left }) {
        return [stage === 'print' && layer && layers ? `Layer ${layer} of ${layers}.` : '',
            left ? `About ${this.minutes(left)} left` : ''].filter(Boolean).join(' ');
    },

    /** Show a picture once it has loaded. Without one, or if there is none, nothing shows. */
    picture(image, url) {
        if (image.dataset.shows === (url || '')) return;
        image.dataset.shows = url || '';
        image.hidden = true;
        image.onload = () => { image.hidden = false; };
        if (url) image.src = url;
    },

    /** The picture of a print that was sent. */
    ofRun(run) {
        return run ? API.opUrl('get_print_picture', { print_id: run.id }) : '';
    },
};
