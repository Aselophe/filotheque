import test from "node:test";
import assert from "node:assert/strict";
import { fileSize } from "../../filament_manager_beta/app/static/js/format.js";

test("taille de fichier : en Go au-delà de 1000 Mo", () => {
  assert.equal(fileSize(3.1 * 1024 ** 2), "3.1 Mo");
  assert.equal(fileSize(4.7 * 1024 ** 3), "4.7 Go");
});
