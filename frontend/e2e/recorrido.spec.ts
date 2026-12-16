import { expect, test, type Page } from "@playwright/test";

const CONTRASENA = "demo-enlace-2026";

async function entrar(page: Page, correo: string) {
  await page.goto("/entrar");
  await page.getByLabel("Correo electrónico").fill(correo);
  await page.getByLabel("Contraseña", { exact: true }).fill(CONTRASENA);
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await page.waitForURL((u) => !u.pathname.startsWith("/entrar"));
}

test("credenciales incorrectas no revelan si el correo existe", async ({ page }) => {
  await page.goto("/entrar");
  await page.getByLabel("Correo electrónico").fill("mesa@demo.invalid");
  await page.getByLabel("Contraseña", { exact: true }).fill("incorrecta");
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await expect(page.getByText("Correo o contraseña incorrectos")).toBeVisible();
});

test("voluntariado entra al portal y de ahí a Mi progreso, sin acceso a otras personas", async ({ page }) => {
  await entrar(page, "voluntario@demo.invalid");
  // Con dos módulos disponibles, todas las personas llegan primero al portal.
  await expect(page).toHaveURL(/\/$/);
  await page.getByRole("link", { name: /Voluntariado/ }).first().click();
  await expect(page).toHaveURL(/\/voluntariado\/mi-progreso$/);
  await expect(page.getByText("Meta del semestre")).toBeVisible();
  await page.goto("/voluntariado/integrantes/2");
  await expect(page.getByRole("heading", { name: "No encontrado" })).toBeVisible();
});

test("coordinación consulta su equipo y no puede registrar", async ({ page }) => {
  await entrar(page, "coordinador@demo.invalid");
  await page.getByRole("navigation", { name: "Principal" }).getByText("Integrantes").click();
  await expect(page.getByRole("cell", { name: "Voluntario Demo A", exact: true })).toBeVisible();
  await expect(page.getByRole("cell", { name: "Voluntario Demo F", exact: true })).toHaveCount(0); // otra comunidad
  await expect(page.getByRole("link", { name: "Registrar actividad" })).toHaveCount(0);
  await page.goto("/voluntariado/registrar");
  await expect(page).toHaveURL(/\/$/);
});

test("Mesa registra una actividad en lote, la revierte y hace un ajuste", async ({ page }) => {
  await entrar(page, "mesa@demo.invalid");
  await page.getByRole("navigation", { name: "Principal" }).getByText("Registrar actividad").click();

  await page.getByLabel("Descripción").fill("Brigada e2e");
  await page.getByLabel("Actividad").selectOption("BRIGADA_DOBLE");
  await page.getByLabel("Fecha").fill("2026-12-05");
  await page.getByLabel("Comunidad", { exact: true }).selectOption("Saucillo");
  await page.getByRole("button", { name: "Asistieron" }).click();
  await page.getByRole("radiogroup", { name: "Estado de Voluntario Demo E" }).getByRole("radio", { name: "Faltó" }).click();
  await page.getByLabel("Comunidad", { exact: true }).selectOption("");
  // La selección se conserva al quitar el filtro.
  await expect(page.getByText(/personas seleccionadas/)).toContainText("3");

  await page.getByRole("button", { name: "Revisar registro" }).click();
  await expect(page.getByText("3 (2 asistieron, 1 faltó)")).toBeVisible();
  await page.getByRole("button", { name: "Guardar registro" }).click();
  await expect(page.getByRole("heading", { name: "Actividad registrada" })).toBeVisible();

  // Expediente: aparece el movimiento y se revierte con motivo y confirmación.
  await page.goto("/voluntariado/integrantes");
  await page.getByRole("link", { name: "Ver expediente de Voluntario Demo D" }).click();
  await page.getByRole("tab", { name: "Movimientos" }).click();
  await page.getByRole("button", { name: /Revertir/ }).first().click();
  const dialogo = page.getByRole("dialog");
  await dialogo.getByLabel("Motivo").fill("Prueba e2e");
  await expect(dialogo.getByRole("button", { name: "Revertir" })).toBeDisabled();
  await dialogo.getByLabel(/el reverso es definitivo/).check();
  await dialogo.getByRole("button", { name: "Revertir" }).click();
  await expect(page.getByText("Revertido").first()).toBeVisible();

  await page.getByRole("button", { name: "Ajuste" }).click();
  await page.getByRole("dialog").getByLabel("Puntos").fill("0.5");
  await page.getByRole("dialog").getByLabel("Motivo").fill("Corrección e2e");
  await page.getByRole("button", { name: "Guardar ajuste" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByText("Corrección e2e")).toBeVisible();
});

test("la fecha de la actividad no puede estar vacía", async ({ page }) => {
  await entrar(page, "mesa@demo.invalid");
  await page.goto("/voluntariado/registrar");
  await page.getByLabel("Descripción").fill("Sin fecha");
  await page.getByRole("button", { name: "Asistieron" }).click();
  await page.getByRole("button", { name: "Revisar registro" }).click();
  await expect(page.getByText("Indica la fecha de la actividad.")).toBeVisible();
});

test("cerrar sesión borra la sesión", async ({ page }) => {
  await entrar(page, "mesa@demo.invalid");
  await page.getByRole("button", { name: /Menú de la cuenta/ }).click();
  await page.getByRole("menuitem", { name: "Cerrar sesión" }).click();
  await expect(page).toHaveURL(/\/entrar$/);
  expect(await page.evaluate(() => sessionStorage.length)).toBe(0);
  await page.goto("/voluntariado/integrantes");
  await expect(page).toHaveURL(/\/entrar$/);
});

test("Mesa da de alta a una persona, le crea cuenta y esa persona entra con la contraseña temporal", async ({ page, browser }) => {
  const nombre = `Voluntario Demo Alta ${Date.now()}`;
  const correo = `alta.${Date.now()}@demo.invalid`;
  await entrar(page, "mesa@demo.invalid");
  await page.goto("/voluntariado/integrantes");
  await page.getByRole("button", { name: "Dar de alta" }).click();
  const alta = page.getByRole("dialog", { name: "Dar de alta" });
  await alta.getByLabel("Nombre completo").fill(nombre);
  await alta.getByLabel("Comunidad").selectOption("Saucillo");
  await alta.getByLabel("Microproyecto").selectOption("PDC");
  await alta.getByRole("button", { name: "Dar de alta" }).click();

  // Expediente nuevo: 16 puntos pendientes.
  await expect(page.getByRole("heading", { name: nombre })).toBeVisible();
  await expect(page.getByText("16.00").first()).toBeVisible();

  await page.getByRole("tab", { name: "Administración" }).click();
  await expect(page.getByText("Sin cuenta.")).toBeVisible();
  await page.getByRole("button", { name: "Cambiar rol" }).click();
  await page.getByLabel("Nuevo rol").selectOption("COORDINADOR");
  await page.getByRole("dialog").getByRole("button", { name: "Cambiar rol" }).click();
  await expect(page.getByText("Coordinador desde")).toBeVisible();

  await page.getByRole("button", { name: "Crear cuenta" }).click();
  await page.getByLabel("Correo").fill(correo);
  await page.getByRole("dialog").getByRole("button", { name: "Crear cuenta" }).click();
  const temporal = (await page.getByTestId("password-temporal").textContent())!.trim();
  expect(temporal.length).toBeGreaterThanOrEqual(10);
  // No se puede cerrar sin confirmar que se copió.
  await expect(page.getByRole("button", { name: "Listo" })).toBeDisabled();
  await page.getByLabel("Ya la copié o la anoté.").check();
  await page.getByRole("button", { name: "Listo" }).click();
  await expect(page.getByText("Activa · contraseña temporal")).toBeVisible();

  // La persona nueva entra y debe cambiar la contraseña.
  const otra = await (await browser.newContext()).newPage();
  await otra.goto("/entrar");
  await otra.getByLabel("Correo electrónico").fill(correo);
  await otra.getByLabel("Contraseña", { exact: true }).fill(temporal);
  await otra.getByRole("button", { name: "Iniciar sesión" }).click();
  await otra.getByLabel("Contraseña temporal").fill(temporal);
  await otra.getByLabel("Contraseña nueva", { exact: true }).fill("una-nueva-segura-2026");
  await otra.getByLabel("Confirma la contraseña nueva").fill("una-nueva-segura-2026");
  await otra.getByRole("button", { name: "Guardar contraseña" }).click();
  await expect(otra).not.toHaveURL(/cambiar/);

  // Mesa desactiva la cuenta.
  await page.getByRole("button", { name: "Desactivar cuenta" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Desactivar" }).click();
  await expect(page.getByText("Desactivada")).toBeVisible();
});
