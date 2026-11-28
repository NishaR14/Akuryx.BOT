import React, { createContext, useContext, useEffect, useState } from "react";
import {
  createUserWithEmailAndPassword,
  onAuthStateChanged,
  sendPasswordResetEmail,
  signInWithEmailAndPassword,
  signOut,
  updateProfile,
} from "firebase/auth";
import { doc, setDoc } from "firebase/firestore";
import { auth, db, firebaseConfigured } from "../firebase";
import { apiFetch } from "../services/api";

const AuthContext = createContext(null);

export function mapAuthError(err) {
  const code = err?.code || "";
  switch (code) {
    case "auth/email-already-in-use":
      return "An account with this email already exists.";
    case "auth/invalid-email":
      return "Please enter a valid email address.";
    case "auth/weak-password":
      return "Password is too weak. Use at least 6 characters with letters and numbers.";
    case "auth/user-not-found":
    case "auth/wrong-password":
    case "auth/invalid-credential":
      return "Incorrect email or password.";
    case "auth/too-many-requests":
      return "Too many attempts. Please wait a moment before trying again.";
    case "auth/network-request-failed":
      return "Network error while contacting Firebase Auth.";
    default:
      return err?.message || "Authentication failed. Please try again.";
  }
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const unsub = onAuthStateChanged(auth, (fbUser) => {
      setUser(fbUser || null);
      setLoading(false);
    });
    return () => unsub();
  }, []);

  async function getIdToken(forceRefresh = false) {
    if (!auth.currentUser) return null;
    return auth.currentUser.getIdToken(forceRefresh);
  }

  async function signup({ name, email, password }) {
    if (!firebaseConfigured) {
      throw new Error(
        "Firebase web config is not set. Add VITE_FIREBASE_* variables to frontend/.env.local."
      );
    }
    const cred = await createUserWithEmailAndPassword(auth, email, password);
    await updateProfile(cred.user, { displayName: name });
    const now = new Date().toISOString();
    // Create users/{uid} profile directly (no password stored) and sync via backend
    try {
      await setDoc(doc(db, "users", cred.user.uid), {
        uid: cred.user.uid,
        name,
        email,
        createdAt: now,
        updatedAt: now,
      });
    } catch {
      // Backend sync below also creates users/{uid} via Admin SDK
    }
    try {
      const token = await cred.user.getIdToken();
      await apiFetch("/api/auth/profile", {
        method: "POST",
        token,
        body: { name, email },
      });
    } catch {
      // Non-fatal if backend is temporarily offline during auth test
    }
    setUser({ ...cred.user, displayName: name });
    return cred.user;
  }

  async function login({ email, password }) {
    if (!firebaseConfigured) {
      throw new Error(
        "Firebase web config is not set. Add VITE_FIREBASE_* variables to frontend/.env.local."
      );
    }
    const cred = await signInWithEmailAndPassword(auth, email, password);
    try {
      const token = await cred.user.getIdToken();
      await apiFetch("/api/auth/profile", { method: "GET", token });
    } catch {
      // Profile sync is best-effort on login
    }
    return cred.user;
  }

  async function resetPassword(email) {
    if (!firebaseConfigured) {
      throw new Error(
        "Firebase web config is not set. Add VITE_FIREBASE_* variables to frontend/.env.local."
      );
    }
    await sendPasswordResetEmail(auth, email);
  }

  async function logout() {
    await signOut(auth);
  }

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        signup,
        login,
        resetPassword,
        logout,
        getIdToken,
        firebaseConfigured,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
