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
