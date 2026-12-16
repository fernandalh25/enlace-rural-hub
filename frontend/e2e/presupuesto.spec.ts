import { expect, test, type Page } from "@playwright/test";

// Presupuesto sobre los datos ficticios de app.demo: cuota de $2,000 en 4 parcialidades,
// fondos de cada comunidad y microproyecto, y pagos de caja inventados.
const CONTRASENA = "demo-enlace-2026";

async function entrar(page: Page, correo: string) {
  await page.goto("/entrar");
  await page.getByLabel("Correo electrónico").fill(correo);
  await page.getByLabel("Contraseña", { exact: true }).fill(CONTRASENA);
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await page.waitForURL((u) => !u.pathname.startsWith("/entrar"));
}

/** Un PNG ficticio distinto en cada corrida (el servidor rechaza archivos repetidos). */
function png(nombre: string) {
  const firma = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
  return { name: nombre, mimeType: "image/png", buffer: Buffer.concat([firma, Buffer.from(crypto.randomUUID())]) };
}

const fila = (page: Page, texto: string) => page.getByRole("row").filter({ hasText: texto });

test("voluntariado envía un comprobante y Mesa lo valida como pago", async ({ page, browser }) => {
  await entrar(page, "voluntario@demo.invalid");
  await page.goto("/presupuesto");
  await expect(page).toHaveURL(/\/presupuesto\/mi-cuenta$/);
  await expect(page.getByText("Solo tú y Mesa ven esta información.")).toBeVisible();

  await page.getByRole("button", { name: "Enviar comprobante de pago" }).click();
  const dialogo = page.getByRole("dialog");
  await dialogo.getByLabel("Monto que pagaste").fill("300");
  await dialogo.getByLabel("Fecha del pago").fill("2026-10-01");
  await dialogo.getByLabel("Comprobante", { exact: true }).setInputFiles(png("transferencia.png"));
  await dialogo.getByRole("button", { name: "Enviar" }).click();
  await expect(dialogo).toHaveCount(0);
  await expect(fila(page, "$300.00").filter({ hasText: "Pendiente" })).toBeVisible();

  // Mesa lo valida desde Aprobaciones; el pago aparece en la cuenta de la persona.
  const mesa = await (await browser.newContext()).newPage();
  await entrar(mesa, "mesa@demo.invalid");
  await mesa.goto("/presupuesto/aprobaciones");
  const pendiente = fila(mesa, "Voluntario Demo A").filter({ hasText: "$300.00" });
  // El archivo solo se descarga con sesión, por la API.
  const descarga = mesa.waitForEvent("download");
  await pendiente.getByRole("button", { name: "Ver" }).click();
  expect((await descarga).suggestedFilename()).toMatch(/^comprobante-\d+\.png$/); // nombre genérico, no el original
  await pendiente.getByRole("button", { name: "Validar" }).click();
  await mesa.getByRole("dialog").getByRole("button", { name: "Validar y registrar pago" }).click();
  await expect(pendiente).toHaveCount(0);

  await page.reload();
  await expect(page.getByText("Saldo a favor")).toBeVisible();
  await expect(fila(page, "$300.00").filter({ hasText: "Validado" })).toBeVisible();
});

test("Mesa registra un pago de caja y la persona queda liquidada", async ({ page }) => {
  await entrar(page, "mesa@demo.invalid");
  await page.goto("/presupuesto/cobranza");
  await page.getByPlaceholder("Buscar por nombre").fill("demo b");
  const b = fila(page, "Voluntario Demo B");
  await expect(b).toContainText("Parcial");
  await b.getByRole("button", { name: "Pago" }).click();
  const dialogo = page.getByRole("dialog");
  await dialogo.getByLabel("Monto recibido").fill("1000");
  await dialogo.getByLabel("Fecha del pago").fill("2026-10-20");
  await dialogo.getByRole("button", { name: "Registrar pago" }).click();
  await expect(dialogo).toHaveCount(0);
  await expect(b).toContainText("Liquidado");

  // La caja registra la entrada.
  await page.getByRole("navigation", { name: "Principal" }).getByText("Caja").click();
  await expect(fila(page, "Voluntario Demo B").first()).toBeVisible();
});

test("coordinación gasta del efectivo de su fondo y Mesa lo da por comprobado", async ({ page, browser }) => {
  await entrar(page, "coordinador@demo.invalid");
  await page.goto("/presupuesto");
  await expect(page).toHaveURL(/\/presupuesto\/mis-fondos$/);
  await expect(page.getByRole("link", { name: /Plomosas · FAP/ })).toBeVisible();
  await expect(page.getByRole("link", { name: /Saucillo/ })).toHaveCount(0); // solo los suyos
  await page.getByRole("link", { name: /Plomosas · FAP/ }).click();

  await page.getByRole("button", { name: "Registrar gasto" }).click();
  const dialogo = page.getByRole("dialog");
  await dialogo.getByLabel("¿En qué se gastó?").fill("Material ficticio e2e");
  await dialogo.getByLabel("Monto").fill("250");
  await dialogo.getByLabel("Fecha").fill("2026-10-15");
  await dialogo.getByLabel("Factura o ticket (opcional)", { exact: true }).setInputFiles(png("ticket.png"));
  await dialogo.getByRole("button", { name: "Registrar gasto" }).click();
  await expect(dialogo).toHaveCount(0);
  await expect(fila(page, "Material ficticio e2e")).toContainText("Por comprobar");

  const mesa = await (await browser.newContext()).newPage();
  await entrar(mesa, "mesa@demo.invalid");
  await mesa.goto("/presupuesto/aprobaciones#gastos");
  const gasto = fila(mesa, "Material ficticio e2e");
  await gasto.getByRole("button", { name: "Comprobado" }).click();
  await mesa.getByRole("dialog").getByRole("button", { name: "Marcar" }).click();
  await expect(gasto).toHaveCount(0);

  await page.reload();
  await expect(fila(page, "Material ficticio e2e")).toContainText("Comprobado");
});

test("la simulación recalcula sin guardar nada", async ({ page }) => {
  await entrar(page, "mesa@demo.invalid");
  await page.goto("/presupuesto/planeacion#simulacion");
  const resultado = page.getByText("Resultado de la simulación").locator("..");
  await expect(resultado.getByText("Transporte")).toBeVisible();
  await page.getByLabel("Brigadas Plomosas SIMPLE").fill("6"); // 2 más, de $5,000 cada una
  await expect(resultado.getByText("+$10,000.00").first()).toBeVisible();

  await page.goto("/presupuesto/planeacion");
  await expect(page.getByText("Proyección vigente").locator("..").getByText("$115,000.00")).toBeVisible();
});

test("cada quien ve solo lo suyo", async ({ page }) => {
  await entrar(page, "voluntario@demo.invalid");
  for (const ruta of ["/presupuesto/tablero", "/presupuesto/cobranza", "/presupuesto/caja", "/presupuesto/fondos/1"]) {
    await page.goto(ruta);
    await expect(page).toHaveURL(/\/$/);
  }
  await page.goto("/presupuesto/mis-fondos");
  await expect(page).toHaveURL(/\/presupuesto\/mi-cuenta$/);
  const nav = page.getByRole("navigation", { name: "Principal" });
  await expect(nav.getByText("Mi cuenta")).toBeVisible();
  await expect(nav.getByText("Cobranza")).toHaveCount(0);

  // La API también lo niega, sin depender del menú.
  const token = await page.evaluate(() => Object.values(sessionStorage).concat(Object.values(localStorage)).find((v) => v.split(".").length === 3));
  const respuesta = await page.request.get("/api/presupuesto/semestres/O26/cuotas", { headers: { Authorization: `Bearer ${token}` } });
  expect(respuesta.status()).toBe(403);
});
