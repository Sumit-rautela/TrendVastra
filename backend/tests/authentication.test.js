import test from "node:test";
import assert from "node:assert/strict";
import bcrypt from "bcrypt";
import { db } from "../src/db/connectToDB.js";
import app from "../src/app.js";

test("cookie login, session restore, admin authorization, and logout", async (t) => {
  process.env.JWT_SECRET = "test-auth-secret";
  const passwordHash = await bcrypt.hash("admin-password", 4);
  const users = [
    { id: 1, name: "Test Admin", email: "admin@example.test", password_hash: passwordHash, role: "admin" },
    { id: 2, name: "Test User", email: "user@example.test", password_hash: passwordHash, role: "user" },
  ];
  let nextUserId = 3;
  const originalExecute = db.execute;

  db.execute = async (query, params = []) => {
    const sql = query.replace(/\s+/g, " ").trim().toLowerCase();
    if (sql.startsWith("select * from users where email = ? or name = ?")) {
      const [email, name] = params;
      return [users.filter((user) => user.email === email || user.name === name)];
    }
    if (sql.startsWith("select * from users where email = ?")) {
      return [users.filter((user) => user.email === params[0])];
    }
    if (sql.startsWith("select * from users where id = ?")) {
      return [users.filter((user) => user.id === Number(params[0]))];
    }
    if (sql.startsWith("insert into users")) {
      const [name, email, password_hash] = params;
      const user = { id: nextUserId++, name, email, password_hash, role: "user" };
      users.push(user);
      return [{ insertId: user.id }];
    }
    if (sql.startsWith("select id,name,email,phone,role created_at from users")) {
      return [users.map(({ id, name, email, role }) => ({ id, name, email, role }))];
    }
    throw new Error(`Unexpected authentication test query: ${query}`);
  };

  const server = app.listen(0, "127.0.0.1");
  t.after(async () => {
    db.execute = originalExecute;
    await new Promise((resolve, reject) => {
      server.close((error) => error ? reject(error) : resolve());
    });
  });
  await new Promise((resolve) => server.once("listening", resolve));
  const baseUrl = `http://127.0.0.1:${server.address().port}`;

  const unauthenticated = await fetch(`${baseUrl}/api/ml/classification/predict`, {
    method: "POST",
  });
  assert.equal(unauthenticated.status, 401);

  const loginResponse = await fetch(`${baseUrl}/api/auth/login`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ email: "admin@example.test", password: "admin-password" }),
  });
  assert.equal(loginResponse.status, 200);
  assert.equal((await loginResponse.json()).user.role, "admin");
  const adminSetCookie = loginResponse.headers.get("set-cookie");
  assert.match(adminSetCookie, /HttpOnly/i);
  const adminCookie = adminSetCookie.split(";")[0];

  const adminEndpoint = await fetch(`${baseUrl}/api/ml/classification/predict`, {
    method: "POST",
    headers: { Cookie: adminCookie },
  });
  assert.equal(adminEndpoint.status, 400);

  const restoredSession = await fetch(`${baseUrl}/api/auth/get-me`, {
    headers: { Cookie: adminCookie },
  });
  assert.equal(restoredSession.status, 200);
  assert.equal((await restoredSession.json()).user.role, "admin");

  const registered = await fetch(`${baseUrl}/api/auth/register`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({
      name: "New User",
      email: "new@example.test",
      password: "new-password",
    }),
  });
  assert.equal(registered.status, 201);
  const registeredCookie = registered.headers.get("set-cookie").split(";")[0];
  const nonAdminEndpoint = await fetch(`${baseUrl}/api/ml/classification/predict`, {
    method: "POST",
    headers: { Cookie: registeredCookie },
  });
  assert.equal(nonAdminEndpoint.status, 403);

  const logoutResponse = await fetch(`${baseUrl}/api/auth/logout`, {
    headers: { Cookie: adminCookie },
  });
  assert.equal(logoutResponse.status, 200);
  assert.match(logoutResponse.headers.get("set-cookie"), /token=;/);

  const afterLogout = await fetch(`${baseUrl}/api/ml/classification/predict`, {
    method: "POST",
  });
  assert.equal(afterLogout.status, 401);
});
