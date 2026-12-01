import { describe, expect, it, vi } from "vitest";

import { createDom, flushAsync, loadScript } from "./support/dom.js";

describe("processing refresh behavior", () => {
    it("pauses automatic replacement during a modal and preserves expanded progress after refresh", async () => {
        const dom =
            createDom(`<button data-jobs-refresh-button data-jobs-refresh-target="#jobs" data-jobs-refresh-interval="1"><span data-jobs-refresh-label></span></button>
            <div id="jobs" data-jobs-auto-refresh><table><tbody><tr id="job-progress-one" class="show"></tr></tbody></table><button data-bs-target="#job-progress-one"></button></div>
            <div class="modal show"></div>`);
        const { document } = dom.window;
        let tick;
        dom.window.setInterval = vi.fn((callback) => {
            tick = callback;
            return 1;
        });
        dom.window.ajaxRefreshFromUrl = vi.fn(async () => {
            document.getElementById("job-progress-one").classList.remove("show");
            return { applied: true };
        });
        loadScript(dom, "jobs.js");
        tick();
        await flushAsync();
        expect(dom.window.ajaxRefreshFromUrl).not.toHaveBeenCalled();
        document.querySelector(".modal").classList.remove("show");
        tick();
        await flushAsync();

        expect(dom.window.ajaxRefreshFromUrl).toHaveBeenCalledWith(dom.window.location.href, "#jobs");
        expect(document.getElementById("job-progress-one").classList.contains("show")).toBe(true);
        expect(document.querySelector('[data-bs-target="#job-progress-one"]').getAttribute("aria-expanded")).toBe(
            "true"
        );
        expect(document.querySelector("[data-jobs-refresh-label]").textContent).toBe("Refresh (1)");
        expect(document.querySelector("[data-jobs-refresh-button]").hasAttribute("aria-disabled")).toBe(false);
        dom.window.close();
    });

    it("polls progress safely and stops after a terminal result while refreshing the processing section", async () => {
        const dom =
            createDom(`<section id="jobs" data-ajax-refresh-target="jobs-actions"><div data-ai-job-progress data-job-status="running" data-job-status-url="/jobs/item">
            <div class="progress"><div data-ai-job-progress-bar></div></div><span data-ai-job-progress-percent></span><p data-ai-job-progress-summary></p><div data-ai-job-progress-log></div>
        </div></section>`);
        const { document } = dom.window;
        let tick;
        let refresh;
        dom.window.setInterval = vi.fn((callback) => {
            tick = callback;
            return 1;
        });
        dom.window.setTimeout = vi.fn((callback) => {
            refresh = callback;
            return 2;
        });
        dom.window.ajaxRefreshFromUrl = vi.fn(async () => ({ applied: true }));
        dom.window.fetch = vi
            .fn()
            .mockResolvedValueOnce({
                ok: true,
                json: async () => ({
                    status: "running",
                    progress_percent: 30,
                    progress_message: "Processed {count}",
                    progress_params: { count: 3 },
                    progress_log: [{ message: "<img src=x onerror=bad()>", level: "warning" }],
                }),
            })
            .mockResolvedValueOnce({
                ok: true,
                json: async () => ({ status: "completed", progress_percent: 100, progress_message: "Done" }),
            });
        loadScript(dom, "jobs.js");
        await flushAsync();
        expect(document.querySelector(".progress").getAttribute("aria-valuenow")).toBe("30");
        expect(document.querySelector("[data-ai-job-progress-summary]").textContent).toBe("Processed 3");
        expect(document.querySelector("[data-ai-job-progress-log]").textContent).toContain("<img src=x onerror=bad()>");
        expect(document.querySelector("img")).toBeNull();

        tick();
        await flushAsync();
        tick();
        await flushAsync();
        refresh();

        expect(dom.window.fetch).toHaveBeenCalledTimes(2);
        expect(document.querySelector(".progress").getAttribute("aria-valuenow")).toBe("100");
        expect(document.querySelector("[data-ai-job-progress-summary]").textContent).toBe("Done");
        expect(dom.window.ajaxRefreshFromUrl).toHaveBeenCalledWith(dom.window.location.href, "#jobs");
        dom.window.close();
    });
});
