# -*- coding: utf-8 -*-
"""
/***************************************************************************
Name                 : Mascaret
Description          : Pre and Postprocessing for Mascaret for QGIS
Date                 : June,2017
copyright            : (C) 2017 by Artelia
email                :
***************************************************************************/

/***************************************************************************
 *                                                                         *
 *   This program is free software; you can redistribute it and/or modify  *
 *   it under the terms of the GNU General Public License as published by  *
 *   the Free Software Foundation; either version 2 of the License, or     *
 *   (at your option) any later version.                                   *
 *                                                                         *
 ***************************************************************************/

TaskMascaret - A QGIS Task for running multiple Mascaret models in parallel using threads.
This module implements a QgsTask that submits multiple model runs to a thread pool,
collects results and emits signals in the original submission order.

"""
import concurrent.futures
import json
import os
import sys
import subprocess
import time
from pathlib import Path
import shutil
import threading
import traceback

from qgis.core import Qgis, QgsMessageLog, QgsTask
from qgis.PyQt.QtCore import pyqtSignal, QObject

from .ClassGetResults import ClassGetResults
from .ClassBCWriter import ClassBCWriter
from ..assim.ClassStorageDB import ClassStorageDB
from ..python_exec import resolve_python_executable
from ..process_utils import run_cancellable

MESSAGE_CATEGORY = "TaskMascaret"


class TaskSignals(QObject):
    model_completed = pyqtSignal(int, dict)
    launch_completed = pyqtSignal(bool)
    model_cancel = pyqtSignal(bool)


class TaskMascaret(QgsTask):

    def __init__(self, description, task_params, max_workers=None, database=None, cond_api=True):
        """Initialize TaskMascaret.

        :param description: Description string for the QGIS task.
        :param task_params: List of dictionaries with model parameters.
        :param max_workers: Maximum number of concurrent worker threads (optional).
        """

        super().__init__(description, QgsTask.CanCancel)
        self.signal = TaskSignals()

        self.task_params = task_params
        self.mdb = database
        self.cond_api = cond_api
        # The psycopg2 connection is shared: serialize database writes between workers
        self._db_lock = threading.Lock()

        self.exc_start_time = None
        self.error_txt = ""

        # Configure thread-based parallelism
        if max_workers is None:
            max_workers = min(len(task_params), (os.cpu_count() or 1))
        self.max_workers = max_workers

        # Ordered queue management
        self.running_futures = {}  # {index: future}
        self.completed_results = {}  # {index: result}
        self.next_to_process = 0  # Next index to process (in-order emission)
        self.next_to_submit = 0  # Next index to submit to executor
        self.total_models = len(task_params)
        self.completed_count = 0
        self.executor = None

    def update_params(self, task_params, max_workers=None):
        """Update the task parameters and optionally max_workers.

        :param task_params: New list of model parameter dicts.
        :param max_workers: New maximum number of parallel workers (optional).
        :return: None
        """
        self.task_params = task_params
        self.total_models = len(task_params)
        if max_workers is None:
            max_workers = min(len(task_params), (os.cpu_count() or 1) * 2)
        self.max_workers = max_workers

    def _submit_next_model(self):
        """Submit the next model to the thread pool if possible.

        :return: True if a model was submitted, False otherwise.
        """
        if self.next_to_submit >= self.total_models:
            return False

        if len(self.running_futures) >= self.max_workers:
            return False

        index = self.next_to_submit
        params = self.task_params[index]

        # Submit the model to the thread pool
        future = self.executor.submit(self.run_model, params, index)
        self.running_futures[index] = future

        self.next_to_submit += 1

        self.on_message(
            f"Launching model (#{index + 1}/{self.total_models}) "
            f"[{len(self.running_futures)}/{self.max_workers} workers active]"
        )

        return True

    def _process_completed_results(self):
        """Process and emit results in submission order even if finished out-of-order.

        This method emits model_completed signals for consecutive results starting
        at self.next_to_process.
        :return: None
        """
        while self.next_to_process in self.completed_results:
            result = self.completed_results.pop(self.next_to_process)

            # Emit the signal for the processed result (in order)
            self.signal.model_completed.emit(self.next_to_process, result)

            self.next_to_process += 1

    def run(self):
        """Main task execution method - runs multiple models in parallel using threads.

        :return: True if task completed successfully, False otherwise.
        """
        self.exc_start_time = time.time()

        try:
            # Create the thread pool executor
            self.executor = concurrent.futures.ThreadPoolExecutor(max_workers=self.max_workers)

            self.on_message(
                f"Starting {self.total_models} models with {self.max_workers} "
                "parallel workers (threads)"
            )

            # Submit the initial workers
            for _ in range(min(self.max_workers, self.total_models)):
                self._submit_next_model()

            # Main loop: process results as they complete
            while self.running_futures or self.next_to_submit < self.total_models:
                if self.isCanceled():
                    self.signal.model_cancel.emit(True)
                    # Shutdown executor without waiting for remaining tasks
                    self.executor.shutdown(wait=False, cancel_futures=True)
                    return False

                # Block until a model finishes (timeout keeps cancellation responsive)
                concurrent.futures.wait(
                    list(self.running_futures.values()),
                    timeout=0.5,
                    return_when=concurrent.futures.FIRST_COMPLETED,
                )
                # Check for completed futures
                done_indices = []
                for index, future in list(self.running_futures.items()):
                    if future.done():
                        done_indices.append(index)

                        try:
                            result = future.result()
                            if not isinstance(result, dict):
                                raise TypeError(f"Invalid result: {result!r}")
                        except Exception as e:
                            # Keep a failed result so in-order emission is never blocked
                            result = {
                                "model_index": index,
                                "success": False,
                                "output": "",
                                "error": f"Error processing model {index + 1}: {e}",
                            }

                        try:
                            # Store the result
                            self.completed_results[index] = result
                            self.completed_count += 1

                            # Emit progress
                            self.on_progress(self.completed_count, self.total_models)

                            # Base message
                            model_id = result.get("model_id", index)
                            if result["success"]:
                                self.on_message(
                                    f"{result.get('output', '')}\n"
                                    f"Model {model_id} (#{index + 1}) completed in "
                                    f"{result.get('execution_time', 0):.1f}s"
                                )
                            else:
                                self.error_txt += (
                                    f"\nModel {model_id} (#{index + 1}): {result['error']}"
                                )
                                self.on_message(f"Model {model_id} (#{index + 1}) failed")

                            # Process results in order
                            self._process_completed_results()

                        except Exception as e:
                            self.error_txt += f"\nError processing model {index + 1}: {str(e)}"
                            self.on_message(f"Error processing model #{index + 1}")

                # Remove completed futures and submit the next ones
                for index in done_indices:
                    del self.running_futures[index]
                    # Submit the next model if available
                    self._submit_next_model()


            # Ensure all results are processed
            self._process_completed_results()

            # Shutdown the pool cleanly
            self.executor.shutdown(wait=True)
            QgsMessageLog.logMessage(
                f"END Run {not bool(self.error_txt)} {self.error_txt}", MESSAGE_CATEGORY, Qgis.Info
            )
            self.signal.launch_completed.emit(not bool(self.error_txt))
            return not bool(self.error_txt)

        except Exception as e:
            self.error_txt = f"Task failed: {str(e)}"
            self.signal.launch_completed.emit(False)
            return False

    def cancel(self):
        """Cancel the task execution and log a summary.

        :return: None
        """
        if self.exc_start_time:
            execution_time = time.time() - self.exc_start_time
            message = (
                f'  Task "{self.description}" was canceled\n'
                f"  Execution time: {execution_time:.2f}s\n"
                f"  Models completed: {self.completed_count}/{self.total_models}"
            )
            QgsMessageLog.logMessage(message, MESSAGE_CATEGORY, Qgis.Warning)
        super().cancel()

    def onCancel(self):
        """Handler called by QGIS when the task is cancelled.

        :return: None
        """
        self.cancel()

    def on_message(self, message):
        """Callback for progress messages.

        :param message: Message text emitted by the task.
        :type message: str
        :return: None
        """
        QgsMessageLog.logMessage(message, "TaskMascaret", Qgis.Info)

    def on_progress(self, completed, total):
        """Callback for progress updates.

        :param completed: Number of completed models.
        :type completed: int
        :param total: Total number of models.
        :type total: int
        :return: None
        """
        percentage = (completed / total) * 100 if total > 0 else 0
        QgsMessageLog.logMessage(
            f"Progress: {completed}/{total} models ({percentage:.1f}%)", "TaskMascaret", Qgis.Info
        )

    def create_json_param(self, folder, filname, params):
        """Create parameter JSON file for subprocess execution.

        :param folder: Destination folder for parameter file.
        :param filname: Output filename.
        :param params: Parameters dictionary to serialize.
        :return: Path to created parameter file.
        """
        # Create parameter input file (with index to avoid conflicts)
        param_file = os.path.join(folder, filname)
        lst_param_api = [
            "name",
            "name_xcas",
            "RUN_REP",
            "BASE_NAME",
            "has_tracer",
            "has_casier",
            "has_assim",
        ]
        d_json = {key: item for key, item in params.items() if key in lst_param_api}
        with open(param_file, "w") as fp:
            json.dump(d_json, fp)
        return param_file

    def build_run_metadata(self, params):
        """Generate normalized names (run, scenario and file) and determine
        whether assimilation data should be stored.

        :param params: Dictionary containing:
            - run_name
            - scen_name
            - BASE_NAME
            - name
            - type_ctrl
        :return: tuple (stock_assim, scen_name, file_name, run_name)
        """

        name_run = params.get("run_name")
        name_scen = params.get("scen_name")
        file_name = params.get("BASE_NAME")

        name = params.get("name")
        type_ctrl = params.get("type_ctrl")

        # Case "init"
        if name == "init":
            file_name = f"{file_name}_init"
            name_scen = f"{name_scen}_init"
        stock_assim = False
        # Case "Analyse..."
        if type_ctrl and name.startswith("Analyse"):
            txt_type = {"ctrlKS": "ctrl_ks", "ctrlLaw": "ctrl_law"}
            if name.endswith("_init"):
                file_name = f"{file_name}_init"
                name_scen = f"{name_scen}_ana_{txt_type.get(type_ctrl, type_ctrl)}_init"
            else:
                name_scen = f"{name_scen}_ana_{txt_type.get(type_ctrl, type_ctrl)}"
                stock_assim = True
        return stock_assim, name_scen, file_name, name_run, type_ctrl

    def run_model(self, params, index):
        """Run a single Mascaret model instance (thread worker).

        :param params: Dictionary containing model parameters.
        :param index: Index of the model in the task list.
        :return: dict containing model results, outputs, errors and timing.
        """
        results = {
            "model_index": index,
            "success": False,
            "output": "",
            "error": "",
            "start_time": time.time(),
            "path_run": params.get("RUN_REP"),
            "id_run": None,
        }
        results_save = {}

        if not params.get("RUN_REP") or not os.path.isdir(params["RUN_REP"]):
            results["error"] = (
                f"Process failed because the folder is not found: {params.get('RUN_REP')}"
            )
            results["execution_time"] = time.time() - results["start_time"]
            return results
        try:

            # Change to the script directory
            script_dir = os.path.dirname(__file__)
            param_file = self.create_json_param(
                params.get("RUN_REP"), f"model_idx{index}.json", params
            )
            _, name_scen, _, name_run, _ = self.build_run_metadata(params)
            results["output"] += f"\n==== Launching Run: {name_run} | Scenario: {name_scen} ====\n"
            results[
                "output"
            ] += f"Folder: {self.get_folder_display_basic(params.get('RUN_REP'), name_scen)}\n"

            if self.cond_api:
                api_dir = os.path.join(script_dir, "..", "api")
                py_exec = resolve_python_executable()
                run_kwargs = self.creat_kwargs(api_dir)
                process = run_cancellable(
                    [py_exec, "ClassAPIMascaret.py", param_file],
                    self.isCanceled,
                    **run_kwargs,
                )
            else:
                test = sys.platform
                path_exe = os.path.join(script_dir, "..", "..", "bin")
                if "linux" in test or test == "cygwin":
                    soft = "./mascaret_linux"
                    source_file = os.path.join(path_exe, "mascaret_linux")
                elif test == "win32":
                    soft = "mascaret.exe"
                    source_file = os.path.join(path_exe, soft)
                else:
                    txt = "{0} platform  doesn't allow to run simulation.".format(test)
                    results["error"] = txt
                    results["execution_time"] = time.time() - results["start_time"]
                    return results

                # Linux (2.x and 3.x) = 'linux2' or 'linux'
                # Windows = 'win32'
                # Windows / Cygwin = 'cygwin'
                shutil.copy2(source_file, params.get("RUN_REP"))
                run_rep = params.get("RUN_REP")
                executable = os.path.join(run_rep, soft)
                process = run_cancellable(
                    [executable],
                    self.isCanceled,
                    cwd=run_rep,
                    text=True,  # stdout/stderr as str
                    check=True,  # raise exception if return code != 0
                    capture_output=True,  # capture stdout/stderr
                    encoding="utf-8",  # uncomment if you want to force encoding
                )

            # print(process.stdout, 'uuu')
            results.update(
                {
                    "success": True,
                    "error": process.stderr,
                    "execution_time": time.time() - results["start_time"],
                }
            )
            results["output"] += process.stdout

            # Check if API ran successfully
            if results["success"]:
                # Verify .opt file
                if not any(f.endswith(".opt") for f in os.listdir(params.get("RUN_REP"))):
                    results["success"] = False
                    raise FileNotFoundError(
                        f"Expected .opt file not found in {params.get('RUN_REP')}"
                    )

                if "Work is done." not in results.get("output", "") and self.cond_api:
                    results["success"] = False
                    results["error"] = results.get("output", "")
                    raise Exception("ClassAPIMascaret failed")

                is_init = params.get("name", "").endswith("init")

                if is_init and self.cond_api and not self._copy_lig_files(params.get("RUN_REP")):
                    results["success"] = False
                    raise Exception(f"No .lig files found #{index}")

                with self._db_lock:
                    results_save = self._save_db(params)
                results["id_run"] = results_save.get("id_run", None)
                results["save_time"] = results_save["save_time"]
                results["output"] += f"{results_save['output']}"
                if not results_save["success"] and self.mdb:
                    results["success"] = False
                    raise Exception(f"Error saving results #{index}\n{results_save['error']}")

                if is_init and not self.cond_api:
                    try:
                        with self._db_lock:
                            self.generate_lig(params, results["id_run"])
                        if not self._copy_lig_files(params.get("RUN_REP")):
                            raise Exception()
                    except Exception:
                        results["success"] = False
                        raise Exception(f"No .lig files found #{index}")

        except subprocess.CalledProcessError as e:
            results["error"] = f"Process failed with exit code {e.returncode}: {e.stderr}"
            results["execution_time"] = time.time() - results["start_time"]
        except Exception as e:
            results["error"] = f"Unexpected error: {str(e)}"
            results["execution_time"] = time.time() - results["start_time"]
        return results

    def get_folder_display_basic(self, full_path, name_scen):
        """Extract display-friendly scenario folder path.

        :param full_path: Full absolute path.
        :param name_scen: Scenario name.
        :return: Normalized relative path from scenario folder.
        """
        # Replace backslashes for consistent formatting
        norm_path = full_path.replace("\\", "/")
        for replc in ["_init", "_ana_ctrl_ks", "_ana_ctrl_law"]:
            name_scen = name_scen.replace(replc, "")
        scen_index = norm_path.find(name_scen)

        if scen_index == -1:
            # name_scen not found
            return full_path

        # Keep from name_scen onwards
        sub = norm_path[scen_index:]
        # On repasse en séparateur Windows
        return sub.replace("/", os.sep)

    def _copy_lig_files(self, folder):
        """Copy all .lig output files to parent directory.

        :param folder: Current working directory containing .lig files.
        :return: ``True`` if files copied, ``False`` if none found or error.
        """
        current_dir = Path(folder)
        # Find all .lig files in current directory
        lig_files = list(current_dir.glob("*.lig"))

        # Check if any .lig files were found
        if not lig_files:
            return False
        # Copy all .lig files
        try:
            for source_file in lig_files:
                destination_file = current_dir.parent / source_file.name
                shutil.copy2(source_file, destination_file)
        except Exception:
            QgsMessageLog.logMessage(
                f"Copy of .lig files failed:\n{traceback.format_exc()}",
                MESSAGE_CATEGORY,
                Qgis.Warning,
            )
            return False
        return True

    def generate_lig(self, params, id_run):
        """Generate .lig output file from initialization model results.

        :param params: Dictionary containing model parameters and paths.
        :param id_run: Id of the run where the init results were saved.
        :return: None
        """
        if id_run is None:
            raise ValueError("No saved init run to build the .lig file")
        path_scen = params.get("RUN_REP")
        cls_bc = ClassBCWriter(self.mdb, path_scen)
        cls_bc.opt_to_lig(id_run, os.path.join(path_scen, "mascaret.lig"))

    def _save_db(self, params):
        """Save model results to database and optionally store assimilation data.

        :param params: Dictionary containing model parameters and run info.
        :return: Dictionary with save status, output, errors, id_run, and timing.
        """
        results = {
            "id_run": None,
            "scenario_db": None,
            "run_db": None,
            "success": False,
            "output": "",
            "error": "",
            "start_time": time.time(),
            "save_time": 0,
        }
        stock_assim, name_scen, file_name, name_run, type_ctrl = self.build_run_metadata(params)

        if not self.mdb:
            results.update(
                {
                    "output": f"No save results {name_run} - {name_scen}",
                    "save_time": time.time() - results["start_time"],
                }
            )
            return results
        try:
            id_run = self.insert_id_run(self.mdb, name_run, name_scen)
            results.update(
                {
                    "id_run": id_run,
                    "scenario_db": name_scen,
                    "run_db": name_run,
                }
            )

            cls_res = ClassGetResults(self.mdb, dbg=params.get("dbg", False))

            cls_res.set_results_database(
                params.get("RUN_REP"),
                id_run,
                params.get("starttime"),
                file_name,
                comments=params.get("comments"),
                tracer=params.get("has_tracer"),
                casier=params.get("has_casier"),
            )

            results["output"] += cls_res.mess.message()
            if cls_res.mess.get_critic_status():
                results.update({"save_time": time.time() - results["start_time"]})
                return results
            # results assim
            if stock_assim:
                path_js = os.path.abspath(os.path.join(params.get("RUN_REP"), ".."))
                cls_storage = ClassStorageDB(self.mdb, id_run, path_js, type_ctrl)
                cls_storage.storage_results()
        except Exception as err:
            results.update(
                {
                    "error": f"{str(err)}\n {traceback.format_exc()}",
                    "save_time": time.time() - results["start_time"],
                }
            )
            return results

        results.update(
            {
                "success": True,
                "save_time": time.time() - results["start_time"],
            }
        )
        return results

    def insert_id_run(self, mdb, run_, scen):
        """Insert run entry in database and return assigned run ID.

        :param mdb: Database connection object.
        :param run_: Run name.
        :param scen: Scenario name.
        :return: Assigned run ID from database.
        """
        return mdb.insert_run(run_, scen)

    def creat_kwargs(self, script_dir):
        """
        Create a dictionary of keyword arguments for subprocess.run
        with secure and cross-platform configuration.

        Parameters
        ----------
        script_dir : str
            Working directory where the subprocess will be executed.

        Returns
        -------
        dict
            Dictionary of keyword arguments ready to be passed to subprocess.run.
        """

        run_kwargs = {
            "cwd": script_dir,  # Working directory for the subprocess
            "text": True,  # Return stdout/stderr as strings instead of bytes
            "check": True,  # Raise CalledProcessError if the command fails
            "capture_output": True,  # Capture stdout and stderr
            "shell": False,  # IMPORTANT: avoid shell=True (prevents B602 vulnerability)
            "stdin": subprocess.DEVNULL,  # Prevent any blocking interactive input
        }

        if os.name == "nt":
            # Windows-specific configuration
            # Hide the console window when running the subprocess
            run_kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

            # Additional startup configuration to suppress the window display
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = 0

            run_kwargs["startupinfo"] = startupinfo

        else:
            # POSIX systems (Linux, macOS)
            # Start the process in a new session (detached from the terminal)
            run_kwargs["start_new_session"] = True

        return run_kwargs
