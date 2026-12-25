import React from 'react';
import { createRoot } from 'react-dom/client';
import '@fontsource/maple-mono/400.css';
import '@fontsource/maple-mono/500.css';
import '@fontsource/maple-mono/600.css';
import '@fontsource/maple-mono/700.css';
import '@fontsource/maple-mono/400-italic.css';
import '@fontsource/maple-mono/600-italic.css';
import 'leaflet/dist/leaflet.css';
import './styles.css';
import App from './App.jsx';

createRoot(document.getElementById('root')).render(<App />);
