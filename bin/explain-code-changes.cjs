#!/usr/bin/env node
"use strict";

const { copyFileSync, lstatSync, mkdirSync, mkdtempSync, readFileSync, renameSync, rmSync } = require("node:fs");
const { homedir } = require("node:os");
const path = require("node:path");
const { files } = require("../package.json");

const packageRoot = path.resolve(__dirname, "..");
const skillName = "explain-code-changes";
const skillPrefix = "skill/";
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

function install(codexHome) {
  const skillsDirectory = path.join(codexHome, "skills");
  const destination = path.join(skillsDirectory, skillName);
  const existing = statIfPresent(destination);

  if (existing) {
    if (isUnchangedInstall(destination, existing)) {
      console.log(`Skill already installed at ${destination}`);
      return;
    }
    throw new Error(`An existing skill differs at ${destination}. Move it aside before installing this version.`);
  }

  mkdirSync(skillsDirectory, { recursive: true });
  const stage = mkdtempSync(path.join(skillsDirectory, `.${skillName}-`));
  try {
    for (const { source, relative } of bundledFiles) {
      const target = path.join(stage, relative);
      mkdirSync(path.dirname(target), { recursive: true });
      copyFileSync(source, target);
    }
    renameSync(stage, destination);
  } finally {
    rmSync(stage, { recursive: true, force: true });
  }
  console.log(`Installed skill at ${destination}`);
}

function printHelp() {
  console.log("Usage: explain-code-changes install [--codex-home DIR]");
  console.log("Installs the skill into the skills directory under CODEX_HOME (default: ~/.codex).");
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

  const hasCustomHome = args.length === 3 && args[1] === "--codex-home" && args[2].trim();
  if (args[0] !== "install" || (args.length !== 1 && !hasCustomHome)) {
    throw new Error("Use explain-code-changes --help for usage.");
  }

  const codexHome = hasCustomHome ? args[2] : process.env.CODEX_HOME || path.join(homedir(), ".codex");
  install(path.resolve(codexHome));
}

try {
  main(process.argv.slice(2));
} catch (error) {
  console.error(`explain-code-changes: ${error.message}`);
  process.exitCode = 1;
}
