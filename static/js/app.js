document.addEventListener("DOMContentLoaded", () => {
  const filter = document.getElementById("status-filter");
  const body = document.getElementById("orders-table-body");
  const emptyMessage = document.getElementById("no-filter-results");

  if (filter && body) {
    filter.addEventListener("change", () => {
      const selected = filter.value;
      const rows = [...body.querySelectorAll("tr[data-status]")];
      let visible = 0;
      rows.forEach((row) => {
        const show = selected === "all" || row.dataset.status === selected;
        row.classList.toggle("d-none", !show);
        if (show) visible += 1;
      });
      if (emptyMessage) emptyMessage.classList.toggle("d-none", visible > 0 || rows.length === 0);
    });
  }

  const dateInput = document.getElementById("dropoff_date");
  if (dateInput && !dateInput.min) {
    const now = new Date();
    dateInput.min = new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  }

  document.querySelectorAll("form.needs-validation").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!form.checkValidity()) {
        event.preventDefault();
        event.stopPropagation();
      }
      form.classList.add("was-validated");
    });
  });

  const copyButton = document.getElementById("copy-order");
  const orderNumber = document.getElementById("new-order-number");
  if (copyButton && orderNumber) {
    copyButton.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(orderNumber.textContent.trim());
        copyButton.textContent = "Copied!";
      } catch (_error) {
        copyButton.textContent = "Select the number above to copy";
      }
    });
  }
});
