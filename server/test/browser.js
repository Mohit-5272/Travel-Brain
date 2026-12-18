// Optional local browser check. Build client/dist and provide playwright-core via NODE_PATH.
const assert = require("node:assert/strict");
const { chromium } = require("playwright-core");

module.exports = async function browserCheck(origin) {
  const browser = await chromium.launch({
    channel: process.env.TRAVEL_BROWSER, headless: true,
    args: ["--disable-background-networking"],
  });
  try {
    async function open() {
      const context = await browser.newContext({ viewport: { width: 1360, height: 900 } });
      await context.route("**/*", route => new URL(route.request().url()).origin === origin
        ? route.continue() : route.abort());
      const page = await context.newPage();
      page.setDefaultTimeout(15000);
      await page.goto(origin);
      await page.getByText("No saved trips yet.").waitFor();
      return page;
    }
    const page = await open();
    const input = page.getByLabel("Describe your trip");
    const cards = page.locator(".sidebar-item");
    async function ask(message) {
      await input.fill(message);
      const stream = page.waitForResponse(r => r.url().includes("/api/travel/stream?"));
      await input.press("Enter");
      // EventSource closes from the client after the save event. Edge can leave
      // response.finished() pending even after the UI has completed the turn.
      await stream;
      await page.locator('textarea:enabled').waitFor();
    }
    await ask("Plan a 5-day trip to Paris from Delhi for 2 people");
    await cards.getByText("Paris").waitFor();
    await page.getByText("New trip").click();
    await ask("Plan a 3-day trip to Tokyo from Delhi");
    await cards.getByText("Tokyo").waitFor();
    await page.reload();
    await cards.getByText("Paris").click();
    await page.getByText("Paris walk 5").waitFor();
    const before = await page.locator(".result-section").last().innerText();
    await ask("Find cheaper hotels");
    const latest = page.locator(".card").last();
    await latest.getByText("Test Inn").waitFor();
    const updated = await latest.innerText();
    assert.match(updated, /Lowest nightly rate found \$80\.00/);
    assert.match(updated, /\$320\.00/);
    assert.equal(await latest.getByText("Paris walk 5").count(), 0);
    await latest.getByText("View full trip plan").click();
    assert.equal(await latest.locator(".result-section").last().innerText(), before);
    await ask("What is the weather?");
    await latest.getByText("Current Weather in Paris").waitFor();
    assert.equal(await latest.getByText("Paris walk 5").count(), 0);
    await page.waitForFunction(() => {
      const r = [...document.querySelectorAll(".bubble-user")].at(-1).getBoundingClientRect();
      const viewport = document.querySelector(".conversation").getBoundingClientRect();
      return r.top >= viewport.top && r.bottom <= viewport.bottom;
    });
    assert.equal(await cards.count(), 2);
    const other = await open();
    assert.equal(await other.locator(".sidebar-item").count(), 0);
    await cards.getByText("Tokyo").click();
    await page.getByText("Tokyo walk 3").waitFor();
    await page.getByText("New trip").click();
    await ask("Plan a 5-day trip to Japan from Delhi for 2 people with a budget of $2,000");
    for (const value of ["$800.00", "$372.00", "$340.80", "$2,612.80", "$612.80"]) {
      assert.ok((await latest.innerText()).includes(value), value);
    }
    await ask("Find cheaper hotels in Japan");
    const [download] = await Promise.all([
      page.waitForEvent("download"), latest.getByTitle("Download as Markdown").click(),
    ]);
    const markdown = await require("node:fs/promises").readFile(await download.path(), "utf8");
    await page.reload();
    await cards.getByText("Japan").click();
    await latest.getByText("Test Inn").waitFor();
    for (const value of ["$800.00", "$200.00", "$315.00", "$2,415.00", "$415.00"]) {
      assert.ok(markdown.includes(value), value);
      assert.ok((await latest.innerText()).includes(value), value);
    }
  } finally {
    await browser.close();
  }
};
