"""Example MultiUse plugin. Copy this file to create your own plugin."""
import tkinter as tk


def register(app):
    app.register_plugin(
        name="Hello Plugin",
        description="A small example showing how plugins can add their own window.",
        action_label="Open example",
        callback=show_example,
    )


def show_example(parent, app):
    parent.configure(bg="#10141c")
    tk.Label(
        parent,
        text="Hello from a MultiUse plugin!",
        bg="#10141c",
        fg="#f2f5f9",
        font=("Segoe UI", 18, "bold"),
    ).pack(padx=24, pady=35)
    tk.Label(
        parent,
        text=f"You are running MultiUse {app.__class__.__name__}.",
        bg="#10141c",
        fg="#9aa8ba",
        font=("Segoe UI", 10),
    ).pack(padx=24)
