import { describe, expect, it } from "vitest";

import { createDom, loadBootstrap, loadScript, stubBootstrapModals } from "./support/dom.js";

describe("calendar day interaction", () => {
    it.each(["Escape", "Close"])("returns focus to the day trigger after Bootstrap dismisses with %s", (dismiss) => {
        const dom = createDom(`
            <div data-calendar-day="2026-12-01"><button data-calendar-day-open="2026-12-01">Review day</button></div>
            <script type="application/json" id="calendar-day-data">{"2026-12-01":{"transactions":[]}}</script>
            <div id="calendar-day-modal" class="modal" tabindex="-1" aria-hidden="true">
                <div class="modal-dialog"><div class="modal-content">
                    <h2 id="calendar-day-modal-title"></h2><p data-calendar-modal-summary></p>
                    <p data-calendar-modal-empty></p><table data-calendar-modal-table><tbody data-calendar-modal-transactions></tbody></table>
                    <a data-calendar-modal-link>Transactions</a><button data-bs-dismiss="modal">Close</button>
                </div></div>
            </div>
        `);
        const { document } = dom.window;
        loadBootstrap(dom);
        loadScript(dom, "core.js");
        loadScript(dom, "calendar.js");
        dom.window.financeApp.runInitializers(document);
        const trigger = document.querySelector("[data-calendar-day-open]");
        const modal = document.getElementById("calendar-day-modal");
        for (let attempt = 0; attempt < 2; attempt += 1) {
            trigger.focus();
            trigger.click();
            expect(document.activeElement).toBe(modal);
            if (dismiss === "Escape") {
                modal.dispatchEvent(new dom.window.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
            } else {
                modal.querySelector("button").click();
            }
            expect(modal.classList.contains("show")).toBe(false);
            expect(document.activeElement).toBe(trigger);
            dom.window.financeApp.runInitializers(document);
        }
        dom.window.close();
    });

    it("opens escaped day details and clears old transactions when an empty day is selected", () => {
        const dom = createDom(`
            <button data-calendar-day-open="2026-12-01">December 1</button>
            <button data-calendar-day-open="2026-12-02">December 2</button>
            <script type="application/json" id="calendar-day-data"></script>
            <div id="calendar-day-modal">
                <h2 id="calendar-day-modal-title"></h2>
                <p data-calendar-modal-summary></p><p data-calendar-modal-empty></p>
                <table data-calendar-modal-table><tbody data-calendar-modal-transactions></tbody></table>
                <a data-calendar-modal-link>Transactions</a>
            </div>
        `);
        const { document } = dom.window;
        const modals = stubBootstrapModals(dom);
        document.getElementById("calendar-day-data").textContent = JSON.stringify({
            "2026-12-01": {
                spending: 12.34,
                income: 0,
                net: -12.34,
                url: "/transactions?day=1",
                transactions: [
                    {
                        description: "<img src=x onerror=bad()>",
                        category: "Food",
                        accountName: "Checking",
                        amount: 12.34,
                        url: "/transactions?search=market",
                    },
                ],
            },
            "2026-12-02": { spending: 0, income: 0, net: 0, url: "/transactions?day=2", transactions: [] },
        });
        loadScript(dom, "core.js");
        loadScript(dom, "calendar.js");
        dom.window.financeApp.runInitializers(document);

        document.querySelector('[data-calendar-day-open="2026-12-01"]').click();

        expect(document.querySelector("[data-calendar-modal-transactions]").textContent).toContain(
            "<img src=x onerror=bad()>"
        );
        expect(document.querySelector("#calendar-day-modal img")).toBeNull();
        expect(document.querySelector("[data-calendar-modal-table]").classList.contains("d-none")).toBe(false);
        expect(document.querySelector("[data-calendar-modal-link]").getAttribute("href")).toBe("/transactions?day=1");

        document.querySelector('[data-calendar-day-open="2026-12-02"]').click();

        expect(document.querySelector("[data-calendar-modal-transactions]").children).toHaveLength(0);
        expect(document.querySelector("[data-calendar-modal-empty]").classList.contains("d-none")).toBe(false);
        expect(document.querySelector("[data-calendar-modal-table]").classList.contains("d-none")).toBe(true);
        expect(document.querySelector("[data-calendar-modal-link]").getAttribute("href")).toBe("/transactions?day=2");
        expect(modals.get(document.getElementById("calendar-day-modal")).show).toHaveBeenCalledTimes(2);
        dom.window.close();
    });
});
