/**
 * player.js
 *
 * A simple, dependency-free Player entity for the example game.
 *
 * Responsibilities:
 *  - Speed-based movement toward a direction vector (velocity kept in sync).
 *  - Health management (damage / heal, clamped to [0, maxHealth]).
 *  - Per-frame update that applies movement and clamps the player to a
 *    simple 800x600 arena.
 *
 * No external dependencies; safe to import anywhere in the project.
 */

/** Default arena dimensions (pixels). */
const ARENA_WIDTH = 800;
const ARENA_HEIGHT = 600;

/**
 * Player entity.
 *
 * Usage example:
 *   const player = new Player({ x: 400, y: 300, speed: 200 });
 *   player.update(dt, { x: 1, y: 0 }); // move right each frame
 *   player.damage(10);
 *   player.heal(5);
 */
export default class Player {
  /**
   * @param {object} [options]
   * @param {number} [options.x=0]        Starting X position (arena pixels).
   * @param {number} [options.y=0]        Starting Y position (arena pixels).
   * @param {number} [options.speed=200]  Movement speed in pixels per second.
   * @param {number} [options.maxHealth=100] Maximum health; health starts full.
   */
  constructor({ x = 0, y = 0, speed = 200, maxHealth = 100 } = {}) {
    // Position (arena pixels).
    this.x = x;
    this.y = y;

    // Velocity (pixels per second). Recomputed by move() each frame;
    // exposed so callers can inspect it (e.g. for animation or recoil).
    this.vx = 0;
    this.vy = 0;

    // Movement speed magnitude (pixels per second).
    this.speed = speed;

    // Health state.
    this.maxHealth = maxHealth;
    this.health = maxHealth;

    // Arena bounds the player is clamped to.
    this.arenaWidth = ARENA_WIDTH;
    this.arenaHeight = ARENA_HEIGHT;
  }

  /** Whether the player is still alive. */
  get isDead() {
    return this.health <= 0;
  }

  /**
   * Move the player toward the given direction vector for `dt` seconds.
   *
   * The direction is normalized so diagonal movement is not faster than
   * cardinal movement. Velocity is set to the intended movement this
   * frame; a zero/missing direction stops the player.
   *
   * @param {number} dt  Time step in seconds.
   * @param {{x: number, y: number}} [dir]  Desired direction (unnormalized).
   */
  move(dt, dir) {
    if (!dir) {
      this.vx = 0;
      this.vy = 0;
      return;
    }

    const len = Math.hypot(dir.x, dir.y);
    // Guard against non-finite input (NaN/Infinity) which would otherwise
    // permanently corrupt position/velocity; also treat a non-finite dt as no-op.
    if (len === 0 || !Number.isFinite(len) || !Number.isFinite(dt) || dt <= 0) {
      this.vx = 0;
      this.vy = 0;
      return;
    }

    // Normalize direction, scale by speed, integrate over dt.
    this.vx = (dir.x / len) * this.speed;
    this.vy = (dir.y / len) * this.speed;
    this.x += this.vx * dt;
    this.y += this.vy * dt;
  }

  /**
   * Reduce health by `amount`. Never goes below 0.
   * Non-positive amounts are ignored.
   *
   * @param {number} amount  Damage to apply.
   * @returns {number} Health after the damage.
   */
  damage(amount) {
    if (!Number.isFinite(amount) || amount <= 0) return this.health;
    this.health = Math.max(0, this.health - amount);
    return this.health;
  }

  /**
   * Increase health by `amount`. Never exceeds maxHealth.
   * Non-positive amounts are ignored.
   *
   * @param {number} amount  Healing to apply.
   * @returns {number} Health after the heal.
   */
  heal(amount) {
    if (!Number.isFinite(amount) || amount <= 0) return this.health;
    this.health = Math.min(this.maxHealth, this.health + amount);
    return this.health;
  }

  /**
   * Clamp the player's position inside the arena bounds.
   */
  clampToArena() {
    this.x = Math.min(Math.max(this.x, 0), this.arenaWidth);
    this.y = Math.min(Math.max(this.y, 0), this.arenaHeight);
  }

  /**
   * Per-frame update: applies movement and clamps to the arena.
   *
   * @param {number} dt  Time step in seconds.
   * @param {{x: number, y: number}} [dir]  Desired movement direction.
   */
  update(dt, dir) {
    this.move(dt, dir);
    this.clampToArena();
  }
}

// Also export the class as a named export for convenience.
export { Player };