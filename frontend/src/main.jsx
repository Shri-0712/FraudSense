import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import App from './App';
import { RoleProvider } from './context/RoleContext';
import { ModelProvider } from './context/ModelContext';
import './index.css';

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <RoleProvider>
      <ModelProvider>
      <BrowserRouter>
        <App />
      </BrowserRouter>
      </ModelProvider>
    </RoleProvider>
  </React.StrictMode>
);
