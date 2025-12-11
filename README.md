# Compiler for chocopy

## Overview

This repository contains a university project built on top of a provided ChocoPy compiler framework. Across four courseworks, the main compiler stages — parsing, semantic analysis, IR lowering, code generation, and optimization — were implemented to produce a functional ChocoPy-to-RISC-V compiler.

## Key Features

- **Coursework 1 Parsing (CW1)**:
  - LL(2) recursive-descent parser
  - Full AST construction and syntax validation
- **Coursework 2 Semantic Analysis (CW2)**:
  - Name resolution and type checking
  - Environment handling and subtype support
- **Coursework 3 Code Generation (CW3)**:
  - Lowering to flat IR and RISC‑V SSA IR
  - Generation of RISC‑V assembly
- **Coursework 4 Optimization (CW4)**:
  - Optimizations: constant folding, dead code elimination
  - Code-size improvements and assembly refinements

## Project Structure

The project is organized into the following directories:

- choco/ — Core compiler implementation: lexer, parser, ASTs, semantic passes, IR lowering and optimization passes.
- riscv/ — Backend and RISC‑V support: assembler-style lexer/parser, RISC‑V dialect/printer and helpers for emitting and testing RISC‑V assembly.
- tests/ — Test suites: unit tests for components (parser, type checker) and end-to-end tests covering the full pipeline including RISC‑V generation.
- tools/ — Command-line helpers and small utilities to run compiler stages, invoke test runners, and perform common developer tasks.

## Setup

See the README files in each coursework directory for setup and run instructions