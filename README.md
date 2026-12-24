# YaIST — Yet another Intelligent Setup Tool

## Introduction

**YaIST** (pronounced /jeɪst/, rhyming with *taste*) is an open-source, AI-assisted Linux system administration control panel inspired by YaST and the practical system administration utilities of MX Linux. It brings existing Linux command-line tools together within a unified, keyboard-driven ncurses interface, making local and remote system administration more accessible without requiring users to memorize numerous commands, arguments and configuration procedures.

![YaIST demonstration](docs/screenshots/yaist-demonstration.gif)

YaIST combines modern Linux storage administration, including dedicated zoned/SMR storage management, with AI-assisted system administration through configurable large language models.

![YaIST — Storage Management](docs/screenshots/yaist-storage.png)

**Modern Storage Administration**

YaIST extends traditional Linux storage administration with dedicated support for zoned storage devices, including applicable Shingled Magnetic Recording (SMR) drives, alongside ZFS, Btrfs, partitioning, disk health monitoring and storage performance analysis.

![YaIST — Artificial Intelligence](docs/screenshots/yaist-artificial-intelligence.png)

**AI-Assisted System Administration**

YaIST integrates configurable large language models into Linux system administration workflows, including software updates, kernel management and dependency resolution.

## Motivation

I started using openSUSE in 2011 and remained loyal to the distribution for more than a decade, primarily because of two outstanding tools: YaST and Snapper. These tools made Linux system administration, maintenance and recovery remarkably convenient.

However, the decision to move away from YaST left me deeply disappointed and pushed me to start distribution hopping again. During this journey, I discovered that Timeshift, combined with Btrfs and grub-btrfs, provided an excellent alternative to Snapper for my workflow. Unfortunately, I could not find an equally satisfactory replacement for YaST.

Rather than continue searching, I decided to build my own through vibe coding. This decision gave birth to YaIST — Yet another Intelligent Setup Tool.

## Philosophy

Linux already has an abundance of powerful command-line utilities. The challenge is often not the absence of functionality but the difficulty of remembering how to access and use it.

YaIST is built on a simple philosophy: do not reinvent the wheel. Instead, make mature Linux administration tools accessible through a centralized control panel, reuse existing open-source solutions where appropriate, and introduce artificial intelligence where it provides genuine practical value.

YaIST aims to support both conventional system administration and AI-assisted problem resolution. With **OK**, users can perform conventional administration operations. With **AI OK**, a configured large language model can investigate errors, resolve dependencies, adapt its execution strategy and verify whether the requested objective has been achieved.

The project also aims to support agentless remote administration through SSH, allowing users to manage multiple Linux machines from a single terminal.

## Safety Principles

AI-assisted administration must respect two fundamental boundaries:

- Never destroy user data.
- Never modify the communication infrastructure upon which remote administration and AI connectivity depend.

The administrator must remain in control of critical system operations.

## Vision

YaIST aims to preserve the convenience of centralized Linux system administration while extending it into the era of artificial intelligence.

It is not an official continuation of YaST, nor is it affiliated with SUSE or MX Linux. It is an independent project inspired by their contributions to the Linux ecosystem and motivated by the practical problems encountered during my own Linux journey.

**Inspired by YaST. Built upon existing Linux tools. Reimagined for the AI era.**