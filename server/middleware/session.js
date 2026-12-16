const session = require("express-session");
const crypto = require("node:crypto");
const PgStore = require("connect-pg-simple")(session);
const { getPool } = require("../db/trips");
const SESSION_TTL_SECONDS = 12 * 60 * 60;

// Keep credential overrides out of plaintext session rows.
class PrivateStore extends PgStore {
  constructor(secret) {
    super({ pool: getPool(), tableName: "travel_sessions" });
    this.key = crypto.hkdfSync("sha256", secret, "", "travel-session-v1", 32);
  }

  set(sid, data, cb) {
    const { cookie, ...values } = data;
    const iv = crypto.randomBytes(12);
    const cipher = crypto.createCipheriv("aes-256-gcm", this.key, iv);
    cipher.setAAD(Buffer.from(sid));
    const body = Buffer.concat([cipher.update(JSON.stringify(values)), cipher.final()]);
    const payload = Buffer.concat([iv, cipher.getAuthTag(), body]).toString("base64");
    super.set(sid, { cookie, payload }, cb);
  }

  get(sid, cb) {
    super.get(sid, (err, row) => {
      if (err || !row) return cb(err, row);
      let values;
      try {
        const buf = Buffer.from(row.payload, "base64");
        const cipher = crypto.createDecipheriv("aes-256-gcm", this.key, buf.subarray(0, 12));
        cipher.setAAD(Buffer.from(sid));
        cipher.setAuthTag(buf.subarray(12, 28));
        values = JSON.parse(Buffer.concat([cipher.update(buf.subarray(28)), cipher.final()]).toString());
      } catch (error) {
        return cb(error);
      }
      cb(null, { ...values, cookie: row.cookie });
    });
  }
}

function createSessionMiddleware() {
  const production = process.env.NODE_ENV === "production";
  if (production && !process.env.SESSION_SECRET?.trim()) throw new Error("SESSION_SECRET is required");
  const secret = process.env.SESSION_SECRET || crypto.randomBytes(32).toString("hex");
  const sameSite = process.env.COOKIE_SAMESITE || (process.env.CORS_ORIGINS ? "none" : "lax");
  const secure = process.env.COOKIE_SECURE === undefined
    ? production || sameSite === "none" : /^(true|1|yes)$/i.test(process.env.COOKIE_SECURE);
  return session({
    name: "travelbrain_session", secret, store: new PrivateStore(secret),
    resave: false, saveUninitialized: false, rolling: true,
    cookie: { maxAge: SESSION_TTL_SECONDS * 1000, httpOnly: true, sameSite, secure },
  });
}

function requireOwner(req, res, next) {
  res.set("Cache-Control", "private, no-store");
  if (!req.session) return res.sendStatus(503);
  if (req.session.ownerId) return next();
  req.session.ownerId = crypto.randomUUID();
  req.session.save(err => err ? res.sendStatus(503) : next());
}

module.exports = { createSessionMiddleware, requireOwner, SESSION_TTL_SECONDS };
