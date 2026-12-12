#!/usr/bin/env node
"use strict";

const { copyFileSync, lstatSync, mkdirSync, mkdtempSync, readFileSync, renameSync, rmSync } = require("node:fs");
const { homedir } = require("node:os");
const path = require("node:path");
const { files } = require("../package.json");

const packageRoot = path.resolve(__dirname, "..");
const skillName = "explain-code-changes";
const skillPrefix = `skills/${skillName}/`;
const bundledFiles = files
  .filter((entry) => entry.startsWith(skillPrefix))
  .map((entry) => ({
    source: path.join(packageRoot, entry),
    relative: entry.slice(skillPrefix.length),
  }));

function statIfPresent(filename) {
  try {
    return lstatSync(filename);
  } catch (error) {
    if (error.code !== "ENOENT" && error.code !== "ENOTDIR") throw error;
    return null;
  }
}

function isUnchangedInstall(destination, stat) {
  if (!stat.isDirectory()) return false;
  return bundledFiles.every(({ source, relative }) => {
    const target = path.join(destination, relative);
    const directory = statIfPresent(path.dirname(target));
    return directory?.isDirectory() &&
      statIfPresent(target)?.isFile() &&
      readFileSync(target).equals(readFileSync(source));
  });
}

function isMatchingSkill(destination, stat) {
  const entrypoint = path.join(destination, "SKILL.md");
  if (!stat.isDirectory() || !statIfPresent(entrypoint)?.isFile()) return false;
  const sections = readFileSync(entrypoint, "utf8").split(/^---\s*$/m, 3);
  return sections.length === 3 && !sections[0].trim() &&
    /^name:[ \t]*explain-code-changes[ \t]*\r?$/m.test(sections[1]);
}

function replaceWithBackup(stage, destination, skillsDirectory) {
  const prefix = path.join(path.dirname(skillsDirectory), `.${skillName}-backup-`);
  const backupDirectory = mkdtempSync(prefix);
  const backup = path.join(backupDirectory, skillName);
  try {
    renameSync(destination, backup);
  } catch (error) {
    rmSync(backupDirectory, { recursive: true, force: true });
    throw error;
  }
  try {
    renameSync(stage, destination);
  } catch (error) {
    if (!statIfPresent(destination)) {
      try {
        renameSync(backup, destination);
      } catch (restoreError) {
        throw new Error(`Install failed: ${error.message}. Backup at ${backup}. Restore failed: ${restoreError.message}`);
      }
      rmSync(backupDirectory, { recursive: true, force: true });
      throw error;
    }
    throw new Error(`Install failed: ${error.message}. Backup at ${backup}.`);
  }
  return backup;
}

function install(skillsDirectory, update) {
  const destination = path.join(skillsDirectory, skillName);
  const existing = statIfPresent(destination);

  if (existing) {
    if (isUnchangedInstall(destination, existing)) {
      console.log(`Skill already installed at ${destination}`);
      return;
    }
    if (!update) {
      throw new Error(`An existing skill differs at ${destination}. Use --update to install this version and keep a backup.`);
    }
    if (!isMatchingSkill(destination, existing)) {
      throw new Error(`The existing entry at ${destination} is not an identifiable ${skillName} skill. Choose a different skills directory.`);
    }
  }

  mkdirSync(skillsDirectory, { recursive: true });
  const stage = mkdtempSync(path.join(skillsDirectory, `.${skillName}-`));
  try {
    for (const { source, relative } of bundledFiles) {
      const target = path.join(stage, relative);
      mkdirSync(path.dirname(target), { recursive: true });
      copyFileSync(source, target);
    }
    if (existing) {
      const backup = replaceWithBackup(stage, destination, skillsDirectory);
      console.log(`Backed up existing skill to ${backup}`);
    } else {
      renameSync(stage, destination);
    }
  } finally {
    rmSync(stage, { recursive: true, force: true });
  }
  console.log(`Installed skill at ${destination}`);
}

function printHelp() {
  console.log("Usage: explain-code-changes install [--agent codex|claude-code|cursor | --skills-dir DIR | --codex-home DIR] [--update]");
  console.log("Default skills directory: ~/.agents/skills");
  console.log("--update keeps a backup of an existing copy of this skill before replacing it.");
}

function parseInstallArgs(args) {
  const targets = new Set(["--agent", "--skills-dir", "--codex-home"]);
  let target;
  let value;
  let update = false;
  for (let index = 0; index < args.length; index++) {
    const option = args[index];
    if (option === "--update" && !update) {
      update = true;
      continue;
    }
    if (targets.has(option) && !target && args[index + 1]?.trim() && !args[index + 1].startsWith("--")) {
      target = option;
      value = args[++index];
      continue;
    }
    throw new Error(`Invalid install option ${option}. Use explain-code-changes --help for usage.`);
  }
  return { target, value, update };
}

function resolveSkillsDirectory(target, value) {
  if (target === "--skills-dir") return path.resolve(value);
  if (target === "--codex-home") return path.resolve(value, "skills");
  if (!target) return path.join(homedir(), ".agents", "skills");

  switch (value) {
    case "codex":
      return path.resolve(process.env.CODEX_HOME || path.join(homedir(), ".codex"), "skills");
    case "claude-code":
      return path.join(homedir(), ".claude", "skills");
    case "cursor":
      return path.join(homedir(), ".cursor", "skills");
    default:
      throw new Error(`Unknown agent ${value}. Use codex, claude-code, cursor, or --skills-dir DIR.`);
  }
}

function main(args) {
  if (
    args.length === 0 ||
    (args.length === 1 && ["--help", "-h"].includes(args[0])) ||
    (args.length === 2 && args[0] === "install" && ["--help", "-h"].includes(args[1]))
  ) {
    printHelp();
    return;
  }

  if (args[0] !== "install") {
    throw new Error("Use explain-code-changes --help for usage.");
  }

  const { target, value, update } = parseInstallArgs(args.slice(1));
  install(resolveSkillsDirectory(target, value), update);
}

try {
  main(process.argv.slice(2));
} catch (error) {
  console.error(`explain-code-changes: ${error.message}`);
  process.exitCode = 1;
}
