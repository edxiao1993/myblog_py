const zoneInput = document.querySelector("[data-browser-zone]");
if (zoneInput && !zoneInput.value) {
    zoneInput.value = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
}
