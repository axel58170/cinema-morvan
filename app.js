// ==================================================
// Configuration & constants
// ==================================================

const DEFAULT_POSTER =
  'data:image/svg+xml;utf8,' +
  encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" width="160" height="240" viewBox="0 0 160 240">` +
      `<rect width="160" height="240" fill="#efe7dc"/>` +
      `<text x="50%" y="50%" fill="#a79a8b" font-size="14" font-family="Alegreya Sans, sans-serif" text-anchor="middle">Film</text>` +
    `</svg>`
  );

// ==================================================
// Global application state
// ==================================================

const movieUrl = title => `?film=${encodeURIComponent(title)}`;

const state = {
  film: null,
  versionFilters: {
    vf: true,
    vost: true,
    vof: true
  },
  cinemaFilters: new Set(),
  showAllDates: false
};

// ==================================================
// Utility helpers (pure functions)
// ==================================================

const parseTimeToMinutes = (timeRaw) => {
  if (!timeRaw) return 0;
  const match = timeRaw.match(/(\d{1,2})h(\d{2})?/i);
  if (!match) return 0;
  const hours = Number(match[1]);
  const minutes = match[2] ? Number(match[2]) : 0;
  return hours * 60 + minutes;
};

const formatDateFR = (dateISO) => {
  const date = new Date(`${dateISO}T00:00:00`);
  return new Intl.DateTimeFormat('fr-FR', {
    weekday: 'long',
    day: '2-digit',
    month: 'long'
  }).format(date);
};

const groupBy = (list, keyFn) => {
  const map = new Map();
  list.forEach((item) => {
    const key = keyFn(item);
    const existing = map.get(key) || [];
    existing.push(item);
    map.set(key, existing);
  });
  return map;
};

const normalize = (value) =>
  (value || '')
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();

const decodeEntities = (value) => {
  if (!value) return '';
  const textarea = document.createElement('textarea');
  textarea.innerHTML = value;
  return textarea.value;
};

const formatCinemaName = (name) => {
  if (!name) return '';
  const city = name.split('–')[0].trim();
  const lower = city.toLocaleLowerCase('fr');
  let titled = lower.replace(/(^|[\s-])([A-Za-zÀ-ÖØ-öø-ÿ])/g, (match, sep, chr) => `${sep}${chr.toLocaleUpperCase('fr')}`);
  titled = titled.replace(/\b(En|Les|La|Le|De|Du|Des)\b/g, (match) => match.toLocaleLowerCase('fr'));
  return titled;
};

const setPosterImage = (img, movieData) => {
  const poster342 = movieData?.poster_url;
  const poster780 = movieData?.poster_url_w780;
  const backdrop = movieData?.backdrop_url;
  const fallback = poster342 || backdrop || DEFAULT_POSTER;
  img.src = fallback;
  if (poster342 && poster780) {
    img.srcset = `${poster342} 342w, ${poster780} 780w`;
    img.sizes = '(max-width: 700px) 100vw, 256px';
  } else {
    img.removeAttribute('srcset');
    img.removeAttribute('sizes');
  }
};

const getTodayISO = () => {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
};

// ==================================================
// Data loading & normalization
// ==================================================

const program = window.PROGRAM || [];
const moviesCatalog = window.MOVIES || [];
const validationWarnings = [];

const isNonEmptyString = (value) => typeof value === 'string' && value.trim().length > 0;

const collectMissingFields = (recordsList, requiredFields, kind) => {
  recordsList.forEach((record, index) => {
    requiredFields.forEach((field) => {
      const value = record?.[field];
      if (!isNonEmptyString(value)) {
        validationWarnings.push({
          kind,
          index,
          field,
          value
        });
      }
    });
  });
};

collectMissingFields(program, ['cinema', 'movie_title', 'date', 'time'], 'screening');
collectMissingFields(moviesCatalog, ['movie_title'], 'movie');

if (validationWarnings.length > 0) {
  console.warn(
    `[data-warning] ${validationWarnings.length} validation issues found in JSON payloads.`,
    validationWarnings
  );
  validationWarnings.forEach((warning) => {
    const record = warning.kind === 'screening' ? program[warning.index] : moviesCatalog[warning.index];
    console.warn(
      `[data-warning] ${warning.kind} #${warning.index} missing ${warning.field}`,
      { value: warning.value, record }
    );
  });
  const dataWarningEl = document.querySelector('#dataWarning');
  if (dataWarningEl) {
    dataWarningEl.hidden = false;
  }
}

const moviesByTitle = new Map(
  moviesCatalog.map((movie) => [normalize(movie.movie_title), movie])
);

const records = program.map((item) => ({
  ...item,
  dateISO: item.date,
  timeRaw: item.time,
  timeMinutes: parseTimeToMinutes(item.time),
  movieKey: item.movie_title
}));

// ==================================================
// Selectors & derived state (filtering, sorting)
// ==================================================

const resultsEl = document.querySelector('#results');
const browse = document.querySelector('#browseFilms');
const search = document.querySelector('#filmSearch');
const inGallery = () => new URLSearchParams(location.search).get('vue') === 'films';
const allFilms = document.querySelector('#allFilms');
const details = document.querySelector('#filmDetails');
const vfFilterEl = document.querySelector('#vfFilter');
const vostFilterEl = document.querySelector('#vostFilter');
const vofFilterEl = document.querySelector('#vofFilter');
const cinemaFiltersEl = document.querySelector('#cinemaFilters');
const lastUpdatedEl = document.querySelector('#lastUpdated');
const showAllDatesEl = document.querySelector('#showAllDates');
const filtersToggleEl = document.querySelector('#openFilters');
const filtersBadgeEl = document.querySelector('#filtersBadge');
const filtersSheetEl = document.querySelector('#filtersSheet');
const filtersBackdropEl = document.querySelector('#filtersBackdrop');
const filtersCloseEl = document.querySelector('#closeFilters');
const activeFilterChipsEl = document.querySelector('#activeFilterChips');


const cinemaStorageKey = 'morvan.cinemas';
const cinemas = [...new Set(records.map(item => item.cinema))]
  .sort((a, b) => a.localeCompare(b, 'fr'));

const loadCinemas = () => {
  try {
    const saved = JSON.parse(localStorage.getItem(cinemaStorageKey));
    if (Array.isArray(saved)) return new Set(cinemas.filter(name => saved.includes(name)));
  } catch {
    // Storage may be disabled or contain an obsolete preference.
  }
  return new Set();
};

const syncCinemas = () => {
  for (const button of cinemaFiltersEl.children) {
    const selected = button.value ? state.cinemaFilters.has(button.value) : !state.cinemaFilters.size;
    button.setAttribute('aria-pressed', String(selected));
  }
};

const buildCinemaOptions = () => {
  // An empty selection means all venues, including any added next month.
  for (const cinema of ['', ...cinemas]) {
    const button = document.createElement('button');
    button.type = 'button';
    button.value = cinema;
    const city = cinema ? formatCinemaName(cinema) : 'Tous';
    button.textContent = city.replace(/-en-Morvan$|-les-Bains$/, '');
    button.setAttribute('aria-label', city);
    button.title = city;
    button.addEventListener('click', () => {
      const selected = state.cinemaFilters;
      if (!cinema) selected.clear();
      else if (!selected.delete(cinema)) selected.add(cinema);
      if (selected.size === cinemas.length) selected.clear();
      try {
        localStorage.setItem(cinemaStorageKey, JSON.stringify([...selected]));
      } catch {
        // Keep filtering for this visit even when persistence is unavailable.
      }
      syncCinemas();
      refreshResults();
    });
    cinemaFiltersEl.appendChild(button);
  }
  syncCinemas();
};

const versionStorageKey = 'morvan.versions';
const versionControls = { vf: vfFilterEl, vost: vostFilterEl, vof: vofFilterEl };

const saveVersions = () => {
  try {
    localStorage.setItem(versionStorageKey, JSON.stringify(state.versionFilters));
  } catch {
    // Preferences still apply for this visit.
  }
};

const getDefaultFilters = () => ({
  showAllDates: false,
  versionFilters: { vf: true, vost: true, vof: true },
});

const isDefaultVersions = (filters) =>
  filters.versionFilters.vf && filters.versionFilters.vost && filters.versionFilters.vof;

const countActiveFilters = (filters) => {
  let count = 0;
  if (filters.showAllDates) count += 1;
  if (!isDefaultVersions(filters)) count += 1;
  return count;
};

const buildActiveFilterChips = (filters) => {
  const chips = [];
  if (filters.showAllDates) {
    chips.push({ key: 'dates', label: 'Dates passées incluses' });
  }
  if (!isDefaultVersions(filters)) {
    const hidden = [];
    if (!filters.versionFilters.vf) hidden.push('doublage');
    if (!filters.versionFilters.vost) hidden.push('sous-titres');
    if (!filters.versionFilters.vof) hidden.push('français d’origine');
    chips.push({ key: 'version', label: 'Sans ' + hidden.join(' ni ') });
  }
  return chips;
};

const updateActiveFilterUI = () => {
  const count = countActiveFilters(state);
  if (filtersBadgeEl) {
    filtersBadgeEl.textContent = count ? String(count) : '';
    filtersBadgeEl.style.display = count ? 'inline-flex' : 'none';
  }
  if (!activeFilterChipsEl) return;
  const chips = buildActiveFilterChips(state);
  activeFilterChipsEl.innerHTML = '';
  if (!chips.length) {
    activeFilterChipsEl.style.display = 'none';
    return;
  }
  activeFilterChipsEl.style.display = 'flex';
  chips.forEach((chip) => {
    const wrapper = document.createElement('div');
    wrapper.className = 'filter-chip';
    wrapper.dataset.filter = chip.key;

    const label = document.createElement('button');
    label.type = 'button';
    label.className = 'filter-chip__label';
    label.textContent = chip.label;
    label.addEventListener('click', () => openFiltersSheet(chip.key));

    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'filter-chip__remove';
    remove.title = `Effacer le filtre « ${chip.label} »`;
    remove.setAttribute('aria-label', remove.title);
    remove.textContent = '×';
    remove.addEventListener('click', () => clearFilter(chip.key));

    wrapper.append(label, remove);
    activeFilterChipsEl.appendChild(wrapper);
  });
};

const syncControlsFromFilters = (filters) => {
  if (showAllDatesEl) showAllDatesEl.checked = filters.showAllDates;
  if (vfFilterEl) vfFilterEl.checked = filters.versionFilters.vf;
  if (vostFilterEl) vostFilterEl.checked = filters.versionFilters.vost;
  if (vofFilterEl) vofFilterEl.checked = filters.versionFilters.vof;

};

const openFiltersSheet = (focusKey) => {
  if (!filtersSheetEl) return;
  syncControlsFromFilters(state);
  filtersSheetEl.classList.add('is-open');
  filtersSheetEl.setAttribute('aria-hidden', 'false');
  filtersSheetEl.dataset.dragOffset = '0';
  if (filtersSheetEl) {
    const panel = filtersSheetEl.querySelector('.filters-sheet__panel');
    if (panel) panel.style.transform = '';
  }
  if (focusKey) {
    const focusMap = {
      dates: 'showAllDates',
      version: 'vfFilter',
    };
    const targetId = focusMap[focusKey];
    if (targetId) {
      setTimeout(() => {
        const el = document.getElementById(targetId);
        if (el) el.focus();
      }, 0);
    }
  }
};

const closeFiltersSheet = () => {
  if (!filtersSheetEl) return;
  filtersSheetEl.classList.remove('is-open');
  filtersSheetEl.setAttribute('aria-hidden', 'true');
  delete filtersSheetEl.dataset.dragOffset;
  if (filtersSheetEl) {
    const panel = filtersSheetEl.querySelector('.filters-sheet__panel');
    if (panel) panel.style.transform = '';
  }
};

const clearFilter = (key) => {
  const defaults = getDefaultFilters();
  if (key === 'dates') state.showAllDates = defaults.showAllDates;
  if (key === 'version') {
    state.versionFilters = defaults.versionFilters;
    saveVersions();
  }

  syncControlsFromFilters(state);
  updateActiveFilterUI();
  render();
};

const buildFilteredList = () => {
  const todayISO = getTodayISO();
  return records
    .filter((item) => {
      if (!state.showAllDates && item.dateISO < todayISO) {
        return false;
      }
      const version = (item.version || '').toUpperCase();
      const originalLanguage = (item.original_language || '').toLowerCase();
      const isVOF = version === 'VOF' || (!version && originalLanguage === 'fr');
      if (version === 'VOST' && !state.versionFilters.vost) {
        return false;
      }
      if (version === 'VF' && !state.versionFilters.vf) {
        return false;
      }
      if (isVOF && !state.versionFilters.vof) {
        return false;
      }
      if (state.cinemaFilters.size && !state.cinemaFilters.has(item.cinema)) {
        return false;
      }
      return true;
    })
    .sort((a, b) => {
      if (a.dateISO !== b.dateISO) return a.dateISO.localeCompare(b.dateISO);
      return a.timeMinutes - b.timeMinutes;
    });
};

// ==================================================
// Rendering (DOM creation & updates)
// ==================================================

const buildShowtimeRow = (item, groupedByCinema) => {
  const row = document.createElement('div');
  row.className = 'showtime';
  const time = document.createElement('div');
  time.className = 'showtime__time';
  time.textContent = item.timeRaw;
  row.appendChild(time);

  const label = document.createElement('div');
  label.className = 'showtime__title';
  if (!state.film) {
    const link = document.createElement('a');
    link.className = 'showtime__movie-link';
    link.href = movieUrl(item.movie_title);
    link.textContent = item.movie_title;
    label.appendChild(link);
  } else if (!groupedByCinema) {
    label.textContent = formatCinemaName(item.cinema);
  }
  if (item.version) {
    const version = document.createElement('span');
    version.className = 'showtime__version-inline';
    version.textContent = item.version;
    label.appendChild(version);
  }
  if (label.hasChildNodes()) row.appendChild(label);
  return row;
};

const renderDateGroups = (groups) => {
  resultsEl.innerHTML = '';

  if (groups.length === 0) {
    const empty = document.createElement('div');
    empty.className = 'empty';
    empty.textContent = 'Aucune séance ne correspond à votre recherche.';
    resultsEl.appendChild(empty);
    return;
  }

  groups.forEach(({ title, items }) => {
    const container = document.createElement('article');
    container.className = 'group';

    const header = document.createElement('div');
    header.className = 'group__header';

    const titleEl = document.createElement('h2');
    titleEl.className = 'group__title';
    titleEl.textContent = title;

    header.appendChild(titleEl);
    container.appendChild(header);

    // An empty cinema selection means all venues. Keep the selector's order.
    const groupedByCinema = state.cinemaFilters.size !== 1;
    const byCinema = groupBy(items, item => item.cinema);
    for (const cinema of cinemas) {
      const screenings = byCinema.get(cinema);
      if (!screenings) continue;

      const list = document.createElement('div');
      list.className = 'showtimes day-schedule';
      if (groupedByCinema) {
        const heading = document.createElement('h3');
        heading.className = 'day-cinema';
        heading.textContent = formatCinemaName(cinema);
        list.appendChild(heading);
      }
      for (const item of screenings) {
        list.appendChild(buildShowtimeRow(item, groupedByCinema));
      }
      container.appendChild(list);
    }

    resultsEl.appendChild(container);
  });
};

const renderGallery = () => {
  const query = normalize(search.value);
  const titles = [...new Set(buildFilteredList().map(item => item.movie_title))]
    .filter(title => normalize(title).includes(query))
    .sort((a, b) => a.localeCompare(b, 'fr'));
  resultsEl.replaceChildren();
  for (const title of titles) {
    const link = document.createElement('a');
    link.className = 'poster-link';
    link.href = movieUrl(title);
    const poster = new Image();
    poster.alt = '';
    poster.loading = 'lazy';
    poster.onerror = () => {
      poster.onerror = null;
      poster.removeAttribute('srcset');
      poster.src = DEFAULT_POSTER;
    };
    setPosterImage(poster, moviesByTitle.get(normalize(title)));
    link.append(poster, title);
    resultsEl.appendChild(link);
  }
  if (!titles.length) {
    const empty = document.createElement('div');
    empty.className = 'empty';
    empty.textContent = 'Aucun film trouvé. Vérifiez votre recherche et vos filtres.';
    resultsEl.appendChild(empty);
  }
};

const render = () => {
  const gallery = !state.film && inGallery();
  browse.hidden = Boolean(state.film);
  browse.textContent = gallery ? '← Séances' : 'Tous les films';
  allFilms.textContent = history.state?.fromGallery ? '← Tous les films' : '← Séances';
  search.hidden = !gallery;
  resultsEl.classList.toggle('poster-grid', gallery);
  resultsEl.setAttribute('aria-label', gallery ? 'Films à l’affiche' : 'Séances');
  allFilms.hidden = details.hidden = !state.film;
  if (gallery) return renderGallery();
  if (state.film) {
    const film = moviesByTitle.get(normalize(state.film)) || {};
    const poster = document.querySelector('#filmPoster');
    setPosterImage(poster, film);
    poster.alt = `Affiche de ${state.film}`;
    poster.hidden = !(film.poster_url || film.backdrop_url);
    poster.onerror = () => { poster.hidden = true; };
    document.querySelector('#filmTitle').textContent = state.film;
    document.querySelector('#filmMeta').textContent = [
      film.release_date?.slice(0, 4), film.duration, film.genre,
      film.director && `De ${film.director}`, film.cast && `Avec ${film.cast}`
    ].filter(Boolean).map(decodeEntities).join(' · ');
    document.querySelector('#filmSynopsis').textContent = decodeEntities(film.blurb);
    const trailer = document.querySelector('#filmTrailer');
    const url = getValidatedTrailerUrl(film.yt_trailer_url);
    trailer.hidden = !url;
    if (url) trailer.href = url.href;
  }
  const items = buildFilteredList().filter(item => !state.film || item.movie_title === state.film);
  renderDateGroups(Array.from(groupBy(items, item => item.dateISO),
    ([day, screenings]) => ({ title: formatDateFR(day), items: screenings })));
};

const renderLastUpdated = () => {
  if (!lastUpdatedEl) return;
  const stamp = window.PROGRAM_LAST_UPDATED;
  if (!stamp) {
    lastUpdatedEl.textContent = '';
    return;
  }
  const date = new Date(stamp);
  if (Number.isNaN(date.getTime())) {
    lastUpdatedEl.textContent = '';
    return;
  }
  const formatted = new Intl.DateTimeFormat('fr-FR', {
    dateStyle: 'medium',
    timeStyle: 'short'
  }).format(date);
  lastUpdatedEl.textContent = `Dernière mise à jour : ${formatted}`;
};

const toolbar = browse.closest('.controls-panel');
const scrollPosition = () => Math.max(0, Math.min(window.scrollY,
  document.documentElement.scrollHeight - window.innerHeight));
const toolbarOrigin = document.querySelector('#toolbarOrigin');
let previousY = scrollPosition();
let hiddenHeight = 0;

const revealToolbar = () => {
  hiddenHeight = 0;
  toolbar.style.top = '0px';
  previousY = scrollPosition();
};

toolbar.addEventListener('focusin', revealToolbar);
window.addEventListener('scroll', () => {
  const y = scrollPosition();
  if (y === 0 || filtersSheetEl.classList.contains('is-open')) {
    revealToolbar();
    return;
  }

  // Sticky positioning handles normal page movement until the bar reaches the top.
  // Limit the inset to the distance past that point, even on a large scroll.
  const pastOrigin = Math.max(0, -toolbarOrigin.getBoundingClientRect().top);
  const limit = Math.min(pastOrigin, toolbar.offsetHeight + 18);
  const next = Math.min(limit, Math.max(0, hiddenHeight + (y - previousY)));
  previousY = y;
  if (next === hiddenHeight) return;
  hiddenHeight = next;
  toolbar.style.top = `-${hiddenHeight}px`;
}, { passive: true });

const refreshResults = () => {
  revealToolbar();
  render();
  const offset = document.querySelector('main').getBoundingClientRect().top - toolbar.offsetHeight - 12;
  if (offset < 0) window.scrollBy(0, offset);
};

const selectedTitle = () => {
  const title = new URLSearchParams(location.search).get('film');
  return records.some(item => item.movie_title === title) ? title : null;
};

const selectFilm = (title) => {
  history.replaceState({ ...history.state, listY: window.scrollY, query: search.value }, '');
  history.pushState({ inlineFilm: true, fromGallery: inGallery() }, '', movieUrl(title));
  state.film = title;
  refreshResults();
  allFilms.focus({ preventScroll: true });
};

browse.addEventListener('click', () => {
  if (inGallery() && history.state?.fromSchedule) return history.back();
  if (inGallery()) {
    history.replaceState(null, '', location.pathname);
  } else {
    history.replaceState({ listY: window.scrollY }, '');
    history.pushState({ fromSchedule: true }, '', '?vue=films');
  }
  search.value = '';
  refreshResults();
});
search.addEventListener('input', renderGallery);
search.addEventListener('keydown', event => {
  if (event.key === 'Enter') resultsEl.querySelector('.poster-link')?.click();
});
resultsEl.addEventListener('click', event => {
  const link = event.target.closest('.showtime__movie-link, .poster-link');
  if (!link || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  selectFilm(link.textContent);
});
allFilms.addEventListener('click', () => {
  if (history.state?.inlineFilm) {
    history.back();
  } else {
    history.replaceState(null, '', location.pathname);
    state.film = null;
    refreshResults();
  }
});
window.addEventListener('popstate', event => {
  state.film = selectedTitle();
  search.value = event.state?.query || '';
  render();
  if (!state.film) {
    browse.focus({ preventScroll: true });
    requestAnimationFrame(() => window.scrollTo(0, event.state?.listY || 0));
  }
});

// ==================================================
// App initialization / bootstrap
// ==================================================

try {
  const saved = JSON.parse(localStorage.getItem(versionStorageKey));
  for (const key of Object.keys(versionControls)) {
    if (typeof saved?.[key] === 'boolean') state.versionFilters[key] = saved[key];
  }
} catch {
  // Use defaults when storage is unavailable or invalid.
}

for (const [key, control] of Object.entries(versionControls)) {
  control.addEventListener('change', () => {
    state.versionFilters[key] = control.checked;
    saveVersions();
    updateActiveFilterUI();
    render();
  });
}

showAllDatesEl.addEventListener('change', (event) => {
  state.showAllDates = event.target.checked;
  updateActiveFilterUI();
  render();
});

document.addEventListener('click', (event) => {
  if (!filtersSheetEl?.classList.contains('is-open')) return;
  const panel = filtersSheetEl.querySelector('.filters-sheet__panel');
  if (!panel) return;
  if (panel.contains(event.target)) return;
  if (filtersToggleEl && filtersToggleEl.contains(event.target)) return;
  closeFiltersSheet();
});

filtersToggleEl?.addEventListener('click', () => {
  openFiltersSheet();
});

filtersBackdropEl?.addEventListener('click', () => {
  closeFiltersSheet();
});

filtersCloseEl?.addEventListener('click', () => {
  closeFiltersSheet();
});

let sheetDragStart = null;
filtersSheetEl?.addEventListener('touchstart', (event) => {
  if (!filtersSheetEl?.classList.contains('is-open')) return;
  const panel = filtersSheetEl.querySelector('.filters-sheet__panel');
  if (!panel) return;
  const touch = event.touches[0];
  sheetDragStart = {
    y: touch.clientY,
    panel
  };
}, { passive: true });

filtersSheetEl?.addEventListener('touchmove', (event) => {
  if (!sheetDragStart) return;
  const touch = event.touches[0];
  const deltaY = touch.clientY - sheetDragStart.y;
  if (deltaY <= 0) return;
  sheetDragStart.panel.style.transform = `translateY(${deltaY}px)`;
  filtersSheetEl.dataset.dragOffset = String(deltaY);
}, { passive: true });

filtersSheetEl?.addEventListener('touchend', () => {
  if (!sheetDragStart) return;
  const delta = Number(filtersSheetEl.dataset.dragOffset || 0);
  sheetDragStart.panel.style.transform = '';
  sheetDragStart = null;
  if (delta > 120) {
    closeFiltersSheet();
  }
});

state.film = selectedTitle();
state.cinemaFilters = loadCinemas();
buildCinemaOptions();
syncControlsFromFilters(state);
renderLastUpdated();
updateActiveFilterUI();
render();
