const analysisForm = document.querySelector("[data-analysis-form]");
if (analysisForm) {
    const button = analysisForm.querySelector("button[type=submit]");
    const status = analysisForm.querySelector("[role=status]");
    analysisForm.addEventListener("submit", (event) => {
        if (button.disabled) {
            event.preventDefault();
            return;
        }
        button.disabled = true;
        status.hidden = false;
    });
    window.addEventListener("pageshow", () => {
        button.disabled = false;
        status.hidden = true;
    });
}
