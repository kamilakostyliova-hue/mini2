const AUTO_DEBOUNCE_MS = 400;

const state = {
    original: null,
    transformed: null,
    restored: null,
    fileName: "brak",
    activeController: null,
    requestToken: 0,
    autoUpdateTimer: null,
    autoUpdateEnabled: false,
    comparisonLoaded: false,
    lastStage: null,
    lastProcessSignature: "",
    lastUnscrambleSignature: "",
    lastWrongKeySignature: "",
    showcaseSteps: [],
    showcaseTimer: null,
    showcaseStepIndex: 0,
    showcasePaused: false,
    richAnimationLoaded: false,
    showcaseRunning: false,
    showcaseLoading: false,
    showcaseLoadPromise: null,
    showcaseLoadSignature: "",
};

const elements = {
    imageInput: document.getElementById("imageInput"),
    demoButton: document.getElementById("demoButton"),
    saveButton: document.getElementById("saveButton"),
    scrambleButton: document.getElementById("scrambleButton"),
    unscrambleButton: document.getElementById("unscrambleButton"),
    wrongKeyButton: document.getElementById("wrongKeyButton"),
    stageSelect: document.getElementById("stageSelect"),
    keySlider: document.getElementById("keySlider"),
    strengthSlider: document.getElementById("strengthSlider"),
    autoUpdateCheckbox: document.getElementById("autoUpdateCheckbox"),
    modeStatus: document.getElementById("modeStatus"),
    keyValue: document.getElementById("keyValue"),
    strengthValue: document.getElementById("strengthValue"),
    statusText: document.getElementById("statusText"),
    loader: document.getElementById("loader"),
    requestProgress: document.getElementById("requestProgress"),
    originalPreview: document.getElementById("originalPreview"),
    originalPlaceholder: document.getElementById("originalPlaceholder"),
    transformedPreview: document.getElementById("transformedPreview"),
    transformedPlaceholder: document.getElementById("transformedPlaceholder"),
    restoredPreview: document.getElementById("restoredPreview"),
    restoredPlaceholder: document.getElementById("restoredPlaceholder"),
    compareBefore: document.getElementById("compareBefore"),
    compareAfter: document.getElementById("compareAfter"),
    compareAfterWrap: document.getElementById("compareAfterWrap"),
    compareSlider: document.getElementById("compareSlider"),
    showcasePreview: document.getElementById("showcasePreview"),
    showcaseStage: document.getElementById("showcaseStage"),
    showcaseProgress: document.getElementById("showcaseProgress"),
    showcaseStartButton: document.getElementById("showcaseStartButton"),
    pauseStepsButton: document.getElementById("pauseStepsButton"),
    showcaseNextButton: document.getElementById("showcaseNextButton"),
    showcaseStepTitle: document.getElementById("showcaseStepTitle"),
    showcaseStepDescription: document.getElementById("showcaseStepDescription"),
    originalInfo: document.getElementById("originalInfo"),
    transformedInfo: document.getElementById("transformedInfo"),
    restoredInfo: document.getElementById("restoredInfo"),
    histogramImage: document.getElementById("histogramImage"),
    histogramNote: document.getElementById("histogramNote"),
    stageComparison: document.getElementById("stageComparison"),
    recoveryText: document.getElementById("recoveryText"),
    wrongKeyText: document.getElementById("wrongKeyText"),
    avalancheText: document.getElementById("avalancheText"),
    cipherText: document.getElementById("cipherText"),
    sizeInfo: document.getElementById("sizeInfo"),
    wrongKeySection: document.getElementById("wrongKeySection"),
    wrongKeyBadge: document.getElementById("wrongKeyBadge"),
    wrongKeyPreview: document.getElementById("wrongKeyPreview"),
    wrongMeanAbsDiff: document.getElementById("wrongMeanAbsDiff"),
    wrongMaxDiff: document.getElementById("wrongMaxDiff"),
    wrongNonZeroRatio: document.getElementById("wrongNonZeroRatio"),
    wrongKeyDescription: document.getElementById("wrongKeyDescription"),
};

const metricNodes = {
    horizontal: document.querySelector('[data-metric="horizontal"]'),
    vertical: document.querySelector('[data-metric="vertical"]'),
    entropy: document.querySelector('[data-metric="entropy"]'),
    changedRatio: document.querySelector('[data-metric="changedRatio"]'),
    processingTime: document.querySelector('[data-metric="processingTime"]'),
};

function currentParams() {
    return {
        stage: Number(elements.stageSelect.value),
        key: Number(elements.keySlider.value),
        strength: Number(elements.strengthSlider.value),
    };
}

function buildProcessSignature() {
    return JSON.stringify({
        original: state.original,
        ...currentParams(),
    });
}

function buildShowcaseSignature() {
    return JSON.stringify({
        original: state.original,
        ...currentParams(),
        mode: "steps",
    });
}

function buildUnscrambleSignature() {
    return JSON.stringify({
        original: state.original,
        transformed: state.transformed,
        ...currentParams(),
        mode: "unscramble",
    });
}

function buildWrongKeySignature() {
    return JSON.stringify({
        original: state.original,
        transformed: state.transformed,
        ...currentParams(),
        mode: "wrong-key",
    });
}

function invalidateCachedResults() {
    state.lastProcessSignature = "";
    state.lastUnscrambleSignature = "";
    state.lastWrongKeySignature = "";
    state.comparisonLoaded = false;
    state.lastStage = null;
    state.richAnimationLoaded = false;
    state.showcaseSteps = [];
    state.showcaseStepIndex = 0;
    state.showcaseRunning = false;
    state.showcaseLoading = false;
    state.showcaseLoadPromise = null;
    state.showcaseLoadSignature = "";
    window.clearTimeout(state.autoUpdateTimer);
    window.clearInterval(state.showcaseTimer);
}

function updateModeStatus() {
    elements.modeStatus.textContent = state.autoUpdateEnabled ? "Tryb auto" : "Tryb reczny";
    elements.autoUpdateCheckbox.checked = state.autoUpdateEnabled;
}

function setStatus(message) {
    elements.statusText.textContent = message;
}

function setProgress(value) {
    elements.requestProgress.style.width = `${Math.max(0, Math.min(100, value))}%`;
}

function setLoading(isLoading) {
    elements.loader.classList.toggle("is-visible", isLoading);
}

function updateSliderLabels() {
    elements.keyValue.textContent = elements.keySlider.value;
    elements.strengthValue.textContent = elements.strengthSlider.value;
}

function resizeImageOnClient(file, maxDimension = 800, quality = 0.88) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => {
            const img = new Image();
            img.onload = () => {
                const longest = Math.max(img.width, img.height);
                const scale = longest > maxDimension ? maxDimension / longest : 1;
                const width = Math.max(1, Math.round(img.width * scale));
                const height = Math.max(1, Math.round(img.height * scale));
                const canvas = document.createElement("canvas");
                canvas.width = width;
                canvas.height = height;
                const ctx = canvas.getContext("2d");
                ctx.drawImage(img, 0, 0, width, height);
                resolve(canvas.toDataURL("image/jpeg", quality));
            };
            img.onerror = () => reject(new Error("Nie udalo sie przeskalowac obrazu."));
            img.src = reader.result;
        };
        reader.onerror = () => reject(new Error("Nie udalo sie odczytac pliku."));
        reader.readAsDataURL(file);
    });
}

async function postJson(url, payload) {
    if (state.activeController) {
        state.activeController.abort();
    }

    const controller = new AbortController();
    state.activeController = controller;
    const token = ++state.requestToken;

    setLoading(true);
    setProgress(18);

    const response = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal: controller.signal,
    });

    setProgress(72);
    const data = await response.json();

    if (token !== state.requestToken) {
        throw new DOMException("Stara odpowiedz zostala pominieta.", "AbortError");
    }

    if (!response.ok) {
        throw new Error(data.error || "Wystapil blad zadania.");
    }

    setProgress(100);
    window.setTimeout(() => {
        if (token === state.requestToken) {
            setProgress(0);
            setLoading(false);
            state.activeController = null;
        }
    }, 220);

    return data;
}

async function postJsonBackground(url, payload) {
    const response = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
    });

    const data = await response.json();
    if (!response.ok) {
        throw new Error(data.error || "Wystapil blad zadania.");
    }

    return data;
}

function resetFade(img, src) {
    if (!img) {
        return;
    }
    if (!src) {
        img.removeAttribute("src");
        img.classList.add("is-hidden");
        img.style.animation = "none";
        img.style.opacity = "0";
        return;
    }
    img.classList.remove("is-hidden");
    img.style.animation = "none";
    img.offsetHeight;
    img.src = src;
    img.style.opacity = "1";
    img.style.animation = "";
}

function updateShowcaseControls() {
    elements.pauseStepsButton.textContent = state.showcasePaused ? "Resume" : "Pause";
}

function getShowcaseStepsFromResponse(data) {
    return data.steps || data.algorithm_steps || [];
}

function showShowcaseStep(index) {
    const steps = state.showcaseSteps || [];
    if (!steps.length) {
        resetFade(elements.showcasePreview, "");
        elements.showcaseStage.textContent = "0%";
        elements.showcaseProgress.style.width = "0%";
        elements.showcaseStepTitle.textContent = "Brak krokow";
        elements.showcaseStepDescription.textContent = "Kliknij Start lub Krok, aby zaladowac pokaz.";
        updateShowcaseControls();
        return;
    }

    state.showcaseStepIndex = Math.max(0, Math.min(index, steps.length - 1));
    const step = steps[state.showcaseStepIndex];
    resetFade(elements.showcasePreview, step.image || "");
    elements.showcaseStage.textContent = `${Number(step.number || 0)}%`;
    elements.showcaseStepTitle.textContent = step.title || `Krok ${state.showcaseStepIndex}`;
    elements.showcaseStepDescription.textContent = step.description || "";
    elements.showcaseProgress.style.width = `${Number(step.number || 0)}%`;
    updateShowcaseControls();
}

function stopShowcasePlayback() {
    state.showcaseRunning = false;
    window.clearInterval(state.showcaseTimer);
}

async function ensureShowcaseSteps(silent = false) {
    const signature = buildShowcaseSignature();

    if (state.showcaseSteps.length && state.showcaseLoadSignature === signature) {
        return;
    }
    if (!state.original) {
        throw new Error("Najpierw wczytaj obraz i wykonaj Scramble.");
    }
    if (state.showcaseLoading && state.showcaseLoadPromise && state.showcaseLoadSignature === signature) {
        await state.showcaseLoadPromise;
        return;
    }

    state.showcaseLoading = true;
    state.showcaseLoadSignature = signature;
    if (!silent) {
        setStatus("Laduje pokaz krok po kroku...");
    }

    state.showcaseLoadPromise = (async () => {
        const data = await postJsonBackground("/api/steps", {
            original: state.original,
            ...currentParams(),
        });
        if (state.showcaseLoadSignature !== signature) {
            return;
        }
        state.showcaseSteps = getShowcaseStepsFromResponse(data);
        state.richAnimationLoaded = state.showcaseSteps.length > 0;
        state.showcaseStepIndex = 0;
        state.showcasePaused = false;
        showShowcaseStep(0);
    })();

    try {
        await state.showcaseLoadPromise;
    } finally {
        state.showcaseLoading = false;
        state.showcaseLoadPromise = null;
    }
}

function preloadShowcaseSteps() {
    if (!state.original) {
        return;
    }
    ensureShowcaseSteps(true).catch(() => {});
}

async function startShowcasePlayback() {
    await ensureShowcaseSteps(false);
    if (!state.showcaseSteps.length) {
        setStatus("Nie udalo sie zaladowac krokow algorytmu.");
        return;
    }

    stopShowcasePlayback();
    state.showcasePaused = false;
    if (state.showcaseStepIndex >= state.showcaseSteps.length - 1) {
        showShowcaseStep(0);
    }
    updateShowcaseControls();

    state.showcaseTimer = window.setInterval(() => {
        if (state.showcasePaused) {
            return;
        }

        if (state.showcaseStepIndex >= state.showcaseSteps.length - 1) {
            stopShowcasePlayback();
            return;
        }

        showShowcaseStep(state.showcaseStepIndex + 1);
    }, 200);

    state.showcaseRunning = true;
    setStatus("Pokaz krok po kroku zostal uruchomiony.");
}

async function nextShowcaseStep() {
    await ensureShowcaseSteps(false);
    if (!state.showcaseSteps.length) {
        setStatus("Nie udalo sie zaladowac krokow algorytmu.");
        return;
    }

    stopShowcasePlayback();
    state.showcasePaused = false;
    const nextIndex = Math.min(state.showcaseStepIndex + 1, state.showcaseSteps.length - 1);
    showShowcaseStep(nextIndex);
    setStatus("Pokazano kolejny krok algorytmu.");
}

function refreshPreviewPanels() {
    resetFade(elements.originalPreview, state.original);
    resetFade(elements.transformedPreview, state.transformed || state.original);
    resetFade(elements.restoredPreview, state.restored || "");
    resetFade(elements.compareBefore, state.original || "");
    resetFade(elements.compareAfter, state.transformed || state.original || "");
    elements.originalInfo.textContent = "Obraz";
    updateStandardPreviewState(elements.originalPreview, elements.originalPlaceholder, Boolean(state.original));
    updateStandardPreviewState(elements.transformedPreview, elements.transformedPlaceholder, Boolean(state.transformed || state.original));
    updateRestoredPreviewState();
}

function updateCompareSlider() {
    elements.compareAfterWrap.style.width = `${elements.compareSlider.value}%`;
}

function updateStandardPreviewState(image, placeholder, hasImage) {
    if (placeholder) {
        placeholder.classList.toggle("is-hidden", hasImage);
    }
    if (!image) {
        return;
    }
    image.classList.toggle("is-hidden", !hasImage);
    image.style.opacity = hasImage ? "1" : "0";
}

function updateRestoredPreviewState() {
    const hasRestored = Boolean(state.restored);
    if (elements.restoredPlaceholder) {
        elements.restoredPlaceholder.classList.toggle("is-hidden", hasRestored);
    }
    if (!hasRestored) {
        elements.restoredPreview.removeAttribute("src");
    }
    elements.restoredPreview.classList.toggle("is-hidden", !hasRestored);
    elements.restoredPreview.style.opacity = hasRestored ? "1" : "0";
    elements.restoredInfo.textContent = hasRestored ? "Unscramble" : "Brak obrazu";
}

function animateNumber(node, value, formatter) {
    const previous = Number(node.dataset.value || 0);
    const next = Number(value || 0);
    node.dataset.value = String(next);
    const duration = 520;
    const start = performance.now();

    function frame(now) {
        const progress = Math.min(1, (now - start) / duration);
        const current = previous + (next - previous) * (1 - (1 - progress) ** 3);
        node.textContent = formatter(current);
        if (progress < 1) {
            requestAnimationFrame(frame);
        }
    }

    requestAnimationFrame(frame);
}

function renderMetrics(analysis, imageSize) {
    animateNumber(metricNodes.horizontal, analysis.correlation_after.horizontal, (value) => value.toFixed(3));
    animateNumber(metricNodes.vertical, analysis.correlation_after.vertical, (value) => value.toFixed(3));
    animateNumber(metricNodes.entropy, analysis.entropy_after, (value) => value.toFixed(3));
    animateNumber(metricNodes.changedRatio, analysis.difference.changed_ratio * 100, (value) => `${value.toFixed(1)}%`);
    if (imageSize) {
        elements.sizeInfo.textContent = `${imageSize.width} x ${imageSize.height}`;
    }
}

function updateHistogram(histogramSrc) {
    elements.histogramImage.src = histogramSrc || "";
}

function updateHistogramDescription(text) {
    if (!elements.histogramNote) {
        return;
    }
    const safeText = text || "Opis histogramu pojawi sie po przetworzeniu obrazu.";
    elements.histogramNote.innerHTML = `<p>${safeText}</p>`;
}

function renderComparison(cards) {
    if (!cards || !cards.length) {
        return;
    }

    elements.stageComparison.innerHTML = cards.map((card) => `
        <article class="comparison-card">
            <h4>${card.label}</h4>
            <p>Entropia: <strong>${card.entropy.toFixed(3)}</strong></p>
            <p>Zmiana pikseli: <strong>${(card.changed_ratio * 100).toFixed(1)}%</strong></p>
            <p>Kor. H: <strong>${card.horizontal_corr.toFixed(3)}</strong></p>
            <p>Kor. V: <strong>${card.vertical_corr.toFixed(3)}</strong></p>
        </article>
    `).join("");
}

function renderConclusions(conclusions) {
    elements.recoveryText.textContent = conclusions.recovery || "";
    elements.wrongKeyText.textContent = conclusions.wrong_key || "";
    elements.avalancheText.textContent = conclusions.avalanche || "";
    elements.cipherText.textContent = conclusions.why_not_cipher || "";
}

async function loadComparisonData() {
    if (!state.original || state.comparisonLoaded) {
        return;
    }

    const signature = state.lastProcessSignature;
    const data = await postJsonBackground("/api/comparison", {
        original: state.original,
        key: Number(elements.keySlider.value),
        strength: Number(elements.strengthSlider.value),
    });

    if (signature !== state.lastProcessSignature) {
        return;
    }

    renderComparison(data.comparison || []);
    state.comparisonLoaded = Boolean(data.comparison && data.comparison.length);
}

async function loadProcessDetails(signature, triggeredByAuto = false) {
    if (!state.original) {
        return;
    }

    const data = await postJsonBackground("/api/process", {
        original: state.original,
        ...currentParams(),
        include_comparison: false,
        include_animation: false,
        include_histogram: true,
        include_analysis: true,
        frame_count: triggeredByAuto ? 7 : 11,
    });

    if (signature !== state.lastProcessSignature) {
        return;
    }

    if (data.analysis_included && data.analysis && Object.keys(data.analysis).length) {
        renderMetrics(data.analysis, data.image_size);
    }
    if (data.histogram_included) {
        updateHistogram(data.histogram);
        updateHistogramDescription(data.histogram_description);
    }
}

function renderWrongKeyAnalysis(data) {
    elements.wrongKeySection.classList.remove("is-hidden");
    elements.wrongKeyBadge.textContent = `Zly klucz: ${data.wrong_key}`;
    resetFade(elements.wrongKeyPreview, data.wrong_data || data.restored || "");
    elements.wrongMeanAbsDiff.textContent = Number(data.metrics?.mean_abs_diff || 0).toFixed(3);
    elements.wrongMaxDiff.textContent = Number(data.metrics?.max_diff || 0).toFixed(0);
    elements.wrongNonZeroRatio.textContent = `${(Number(data.metrics?.non_zero_ratio || 0) * 100).toFixed(1)}%`;
    elements.wrongKeyDescription.textContent =
        data.description ||
        "Minimalna zmiana klucza prowadzi do znaczacych roznic w obrazie, co wskazuje na wysoka wrazliwosc algorytmu na parametry.";
}

function pauseShowcase() {
    if (!state.showcaseSteps.length) {
        setStatus("Najpierw wykonaj Scramble, aby zobaczyc kroki algorytmu.");
        return;
    }
    state.showcasePaused = !state.showcasePaused;
    updateShowcaseControls();
    setStatus(
        state.showcasePaused
            ? "Animacja krok po kroku zostala zatrzymana."
            : "Animacja krok po kroku zostala wznowiona."
    );
}

function applyProcessResponse(data, signature) {
    state.original = data.original;
    state.transformed = data.transformed;
    state.restored = null;
    state.showcaseSteps = [];
    state.lastProcessSignature = signature;
    state.lastUnscrambleSignature = "";
    state.lastWrongKeySignature = "";
    state.lastStage = currentParams().stage;
    state.comparisonLoaded = Boolean(data.comparison && data.comparison.length);
    state.richAnimationLoaded = false;
    state.showcaseStepIndex = 0;
    state.showcasePaused = false;
    state.showcaseLoading = false;
    state.showcaseLoadPromise = null;
    state.showcaseLoadSignature = "";
    stopShowcasePlayback();

    elements.wrongKeySection.classList.add("is-hidden");
    refreshPreviewPanels();
    metricNodes.processingTime.textContent = `${Number(data.processing_time_ms || 0).toFixed(2)} ms`;
    if (data.analysis_included && data.analysis && Object.keys(data.analysis).length) {
        renderMetrics(data.analysis, data.image_size);
    }
    if (data.histogram_included) {
        updateHistogram(data.histogram);
        updateHistogramDescription(data.histogram_description);
    }
    if (data.comparison_included) {
        renderComparison(data.comparison);
    }
    renderConclusions(data.conclusions);
    showShowcaseStep(0);
    elements.transformedInfo.textContent = `Etap ${data.stage}`;
    updateCompareSlider();
}

async function runScramble(triggeredByAuto = false, forceComparison = false) {
    if (!state.original) {
        setStatus("Najpierw wczytaj obraz lub uruchom tryb demo.");
        return;
    }

    const signature = buildProcessSignature();
    const shouldLoadComparison = forceComparison || !state.comparisonLoaded || currentParams().stage !== state.lastStage;
    if (signature === state.lastProcessSignature) {
        setStatus(triggeredByAuto ? "Tryb auto: parametry bez zmian." : "Ten wynik jest juz aktualny.");
        return;
    }

    setStatus(triggeredByAuto ? "Tryb auto: szybko aktualizuje obraz..." : "Przeksztalcam obraz...");
    const data = await postJson("/api/process", {
        original: state.original,
        ...currentParams(),
        include_comparison: false,
        include_animation: false,
        include_histogram: false,
        include_analysis: false,
        frame_count: 5,
    });

    applyProcessResponse(data, signature);
    preloadShowcaseSteps();

    if (shouldLoadComparison) {
        loadComparisonData().catch(() => {
            state.comparisonLoaded = false;
        });
    }
    loadProcessDetails(signature, triggeredByAuto).catch(() => {});
    setStatus(triggeredByAuto ? "Tryb auto: obraz gotowy, analiza doczytywana." : "Scramble wykonany, analiza doczytywana.");
}

async function runUnscramble() {
    if (!state.original || !state.transformed) {
        setStatus("Najpierw wykonaj scramble.");
        return;
    }

    const signature = buildUnscrambleSignature();
    if (signature === state.lastUnscrambleSignature) {
        setStatus("Unscramble dla tych parametrow jest juz aktualny.");
        return;
    }

    setStatus("Odtwarzam obraz poprawnym kluczem...");
    const data = await postJson("/api/unscramble", {
        original: state.original,
        transformed: state.transformed,
        ...currentParams(),
    });

    state.restored = data.restored;
    state.lastUnscrambleSignature = signature;
    resetFade(elements.restoredPreview, state.restored);
    updateRestoredPreviewState();
    elements.recoveryText.textContent = data.conclusions.recovery;
    setStatus("Unscramble wykonany.");
}

async function runWrongKey() {
    if (!state.original || !state.transformed) {
        setStatus("Najpierw wykonaj scramble.");
        return;
    }

    const signature = buildWrongKeySignature();
    if (signature === state.lastWrongKeySignature) {
        setStatus("Analiza zlego klucza dla tych parametrow jest juz aktualna.");
        return;
    }

    setStatus("Analizuje zly klucz...");
    const data = await postJson("/api/wrong-key", {
        original: state.original,
        transformed: state.transformed,
        ...currentParams(),
    });

    state.lastWrongKeySignature = signature;
    renderWrongKeyAnalysis(data);
    elements.wrongKeyText.textContent = data.conclusions.wrong_key;
    setStatus("Analiza blednego klucza gotowa.");
}

function scheduleAutoUpdate() {
    window.clearTimeout(state.autoUpdateTimer);

    if (!state.autoUpdateEnabled || !state.original) {
        return;
    }

    const nextSignature = buildProcessSignature();
    if (nextSignature === state.lastProcessSignature) {
        return;
    }

    state.autoUpdateTimer = window.setTimeout(() => {
        runScramble(true).catch(handleError);
    }, AUTO_DEBOUNCE_MS);
}

function handleSourceChanged(message) {
    invalidateCachedResults();
    state.restored = null;
    elements.wrongKeySection.classList.add("is-hidden");
    refreshPreviewPanels();
    showShowcaseStep(0);
    setStatus(
        state.autoUpdateEnabled
            ? `${message} Tryb auto czeka ${AUTO_DEBOUNCE_MS} ms i przeliczy obraz.`
            : `${message} Tryb reczny: kliknij Scramble, Unscramble lub Zly klucz.`
    );
    scheduleAutoUpdate();
}

async function loadDemo() {
    setStatus("Laduje obraz demonstracyjny...");
    const data = await postJson("/api/demo", {});
    state.original = data.image;
    state.transformed = data.image;
    state.restored = null;
    state.fileName = data.name;
    refreshPreviewPanels();
    handleSourceChanged("Obraz demo zostal przygotowany.");
}

async function saveResults() {
    if (!state.transformed || !state.restored) {
        setStatus("Brakuje wynikow do zapisania.");
        return;
    }

    const data = await postJson("/api/save", {
        transformed: state.transformed,
        restored: state.restored,
    });

    setStatus(`Zapisano wyniki: ${data.saved.transformed} i ${data.saved.restored}`);
}

function handleError(error) {
    if (error?.name === "AbortError") {
        return;
    }
    setProgress(0);
    setLoading(false);
    state.activeController = null;
    state.showcaseLoading = false;
    state.showcaseLoadPromise = null;
    setStatus(error.message || "Wystapil blad.");
}

elements.imageInput.addEventListener("change", async (event) => {
    const [file] = event.target.files || [];
    if (!file) {
        return;
    }

    try {
        state.original = await resizeImageOnClient(file);
        state.transformed = state.original;
        state.restored = null;
        state.fileName = file.name;
        refreshPreviewPanels();
        handleSourceChanged("Nowy obraz zostal wczytany.");
    } catch (error) {
        handleError(error);
    }
});

elements.stageSelect.addEventListener("change", () => {
    handleSourceChanged("Etap zostal zmieniony.");
});

elements.keySlider.addEventListener("input", () => {
    updateSliderLabels();
    handleSourceChanged("Klucz zostal zmieniony.");
});

elements.strengthSlider.addEventListener("input", () => {
    updateSliderLabels();
    handleSourceChanged("Sila chaosu zostala zmieniona.");
});

elements.autoUpdateCheckbox.addEventListener("change", () => {
    state.autoUpdateEnabled = elements.autoUpdateCheckbox.checked;
    updateModeStatus();
    setStatus(state.autoUpdateEnabled ? "Tryb auto wlaczony." : "Tryb reczny wlaczony.");
    scheduleAutoUpdate();
});

elements.compareSlider.addEventListener("input", updateCompareSlider);
elements.demoButton.addEventListener("click", () => loadDemo().catch(handleError));
elements.saveButton.addEventListener("click", () => saveResults().catch(handleError));
elements.scrambleButton.addEventListener("click", () => runScramble(false, true).catch(handleError));
elements.unscrambleButton.addEventListener("click", () => runUnscramble().catch(handleError));
elements.wrongKeyButton.addEventListener("click", () => runWrongKey().catch(handleError));
elements.showcaseStartButton.addEventListener("click", () => startShowcasePlayback().catch(handleError));
elements.pauseStepsButton.addEventListener("click", pauseShowcase);
elements.showcaseNextButton.addEventListener("click", () => nextShowcaseStep().catch(handleError));

updateSliderLabels();
updateCompareSlider();
updateModeStatus();
showShowcaseStep(0);
updateRestoredPreviewState();
