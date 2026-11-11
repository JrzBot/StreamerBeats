// StreamerBeats Firebot integration
// Copyright (C) 2026 JrzBot
// SPDX-License-Identifier: GPL-3.0-only
'use strict';

const DEFAULT_BASE_URL = 'http://127.0.0.1:8765';

const ACTIONS = [
  'song',
  'nextsong',
  'upnext',
  'request',
  'wrongsong',
  'pause',
  'play',
  'requests-on',
  'requests-off',
  'volume',
  'skip',
  'songlike'
];

exports.getScriptManifest = () => ({
  name: 'StreamerBeats',
  description: 'One Firebot integration script for all StreamerBeats chat commands.',
  author: 'JrzBot',
  version: '1.0.0',
  firebotVersion: '5'
});

exports.getDefaultParameters = () => Promise.resolve({
  action: {
    type: 'enum',
    description: 'StreamerBeats action for this command.',
    default: 'song',
    options: ACTIONS
  },
  baseUrl: {
    type: 'string',
    description: 'StreamerBeats local server address.',
    secondaryDescription: '127.0.0.1 and localhost mean this computer. Keep the default when Firebot and StreamerBeats run on the same computer.',
    default: DEFAULT_BASE_URL
  }
});

function getUsername(runRequest) {
  const metadata = runRequest?.trigger?.metadata || {};
  return String(metadata.username || runRequest?.username || 'viewer').replace(/^@/, '').trim();
}

function getArgs(runRequest) {
  const metadata = runRequest?.trigger?.metadata || {};
  const args = metadata?.userCommand?.args;
  if (Array.isArray(args)) return args.map(String);
  if (typeof args === 'string') return args.trim() ? args.trim().split(/\s+/) : [];
  return [];
}

function endpointFor(action) {
  const map = {
    song: ['GET', '/api/firebot/song'],
    nextsong: ['GET', '/api/firebot/nextsong'],
    upnext: ['GET', '/api/firebot/upnext'],
    request: ['POST', '/api/firebot/request'],
    wrongsong: ['POST', '/api/firebot/wrongsong'],
    pause: ['POST', '/api/firebot/srpause'],
    play: ['POST', '/api/firebot/srplay'],
    'requests-on': ['POST', '/api/firebot/sron'],
    'requests-off': ['POST', '/api/firebot/sroff'],
    volume: ['POST', '/api/firebot/volume'],
    skip: ['POST', '/api/firebot/skip'],
    songlike: ['POST', '/api/firebot/songlike']
  };
  return map[action];
}

function buildBody(action, username, args) {
  if (action === 'request') {
    const query = args.join(' ').trim();
    if (!query) throw new Error('Usage: !sr <song name or Apple Music URL>');
    return { username, requester: username, query, song: query };
  }

  if (action === 'volume') {
    const value = Number(args[0]);
    if (!Number.isFinite(value)) throw new Error('Usage: !vol <0-50>');
    return { username, volume: value, percent: value };
  }

  return { username, requester: username };
}

function callStreamerBeats(requestModule, method, url, body) {
  return new Promise((resolve, reject) => {
    const options = {
      method,
      url,
      json: true,
      timeout: 10000,
      headers: { 'Content-Type': 'application/json' }
    };

    if (method !== 'GET') options.body = body;

    requestModule(options, (error, response, responseBody) => {
      if (error) return reject(new Error(`Cannot reach StreamerBeats: ${error.message || error}`));
      const statusCode = response?.statusCode || 0;
      if (statusCode < 200 || statusCode >= 300) {
        const detail = responseBody?.message || responseBody?.error || `HTTP ${statusCode}`;
        return reject(new Error(String(detail)));
      }
      resolve(responseBody || {});
    });
  });
}

function chatResponse(message) {
  return {
    success: true,
    effects: [
      {
        type: 'firebot:chat',
        chatter: 'Bot',
        message: String(message)
      }
    ]
  };
}

exports.run = async (runRequest) => {
  try {
    const requestModule = runRequest?.modules?.request;
    if (typeof requestModule !== 'function') {
      throw new Error('Firebot did not provide its request module.');
    }

    const action = String(runRequest?.parameters?.action || 'song');
    const endpoint = endpointFor(action);
    if (!endpoint) throw new Error(`Unknown StreamerBeats action: ${action}`);

    const baseUrl = String(runRequest?.parameters?.baseUrl || DEFAULT_BASE_URL).trim().replace(/\/+$/, '');
    if (!/^https?:\/\//i.test(baseUrl)) throw new Error('StreamerBeats address must start with http:// or https://');

    const username = getUsername(runRequest);
    const args = getArgs(runRequest);
    const [method, path] = endpoint;
    const body = buildBody(action, username, args);
    const result = await callStreamerBeats(requestModule, method, `${baseUrl}${path}`, body);
    const message = result.message || result.error || 'StreamerBeats completed the action.';
    return chatResponse(message);
  } catch (error) {
    const message = error?.message || String(error);
    return {
      success: false,
      errorMessage: `StreamerBeats: ${message}`,
      effects: []
    };
  }
};
