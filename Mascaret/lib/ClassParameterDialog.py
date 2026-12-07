# -*- coding: utf-8 -*-

"""
/***************************************************************************
Name                 : Mascaret
Description          : Mascaret parameters
Date                 : septembre 2017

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
"""
import ast
import os

from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QRadioButton,
    QSpinBox,
)
from qgis.PyQt.uic import loadUi


class ClassParameterDialog(QDialog):
    def __init__(self, mgis, kernel):
        QDialog.__init__(self)
        self.mgis = mgis
        self.mdb = self.mgis.mdb

        self.kernel = kernel

        self.ui = loadUi(os.path.join(self.mgis.masplugPath, "ui/ui_parameter.ui"), self)

        self.combo = {}
        self.libel_var = []
        self.variables = []
        self.exclusion = {}
        self.par = {}

        self.init_ui()

        self.ui.actionEvenement.triggered.connect(self.ch_event)
        self.ui.actionRadioButton_law.triggered.connect(self.ch_event)
        self.ui.buttonBox_valid.accepted.connect(self.accept_dialog)
        self.ui.buttonBox_valid.rejected.connect(self.reject)
        fct = self.selb(self.ui.box_velocity)
        self.ui.actionbox_velocity.triggered.connect(fct)
        fct = self.selb(self.ui.box_stress)
        self.ui.actionbox_stress.triggered.connect(fct)
        fct = self.selb(self.ui.box_hydro)
        self.ui.actionbox_hydro.triggered.connect(fct)
        fct = self.selb(self.ui.box_time)
        self.ui.actionbox_time.triggered.connect(fct)
        fct = self.selb(self.ui.box_coef)
        self.ui.actionbox_coef.triggered.connect(fct)
        fct = self.selb(self.ui.box_WaterLevel)
        self.ui.actionbox_WaterLevel.triggered.connect(fct)
        self.ui.initialisationAuto.toggled.connect(self.ch_init_auto)
        self.ch_init_auto(self.ui.initialisationAuto.isChecked())
        self.decentrement.hide()

    def init_ui(self):
        """initialisation GUI"""
        self.combo = {
            "code": {1: "Steady", 2: "Unsteady", 3: "Transcritical"},
            "compositionLits": {0: "Aucun", 1: "Debord", 2: "fond/berge"},
            "option": {
                1: "Sections de calcul",
                2: "couche Points de sortie",
                3: "couche profils + amont/aval singularite",
            },
            "postProcesseur": {1: "Rubens", 2: "Opthyca"},
            "critereArret": {
                1: "Temps maximum",
                2: "Nombre de pas de temps max",
                3: "Cote maximale de controle",
            },
        }

        self.libel_var = [
            "Bottom elevation",
            "Left bank water level",
            "Right bank water level",
            "Minor friction coefficient",
            "Major friction coefficient",
            "Water level",
            "Flow rate in minor river bed",
            "Flow rate in major river bed",
            "Wetted area of minor river bed",
            "Wetted area of major river bed",
            "Froude number",
            "Coefficient beta of Debord's formula",
            "Surface width of minor river bed",
            "Surface width of major river bed",
            "Surface width of storage area",
            "Wetted perimeter of minor river bed",
            "Wetted perimeter of major river bed",
            "Hydaulic radius of minor river bed",
            "Hydaulic radius of major river bed",
            "Velocity of minor river bed",
            "Velocity of major river bed",
            "Bottom shear stress",
            "Water depth",
            "Average water depth",
            "Flow rate in left major river bed",
            "Flow rate in right major river bed",
            "Wetted area of storage area",
            "Cumulative volume of the active river bed",
            "Cumulative volume of the storage area",
            "Hydraulic head",
            "Maximal water level",
            "Date of maximal water level",
            "Velocity for the maximal water level",
            "Minimal water level",
            "Date of minimal water level",
            "Minimum minor river bed velocity",
            "Maximum minor river bed velocity",
            "Maximum surface width",
            "Arrival time of the floodwave",
            "Maximum flow rate",
            "Date of maximum flow rate",
            "Maximum energy",
            "Total wetted area",
            "Basin water level",
            "Basin area",
            "Basin volume",
            "Link flow rate",
            "Link velocity",
        ]

        self.variables = [
            "ZREF",
            "RGC",
            "RDC",
            "KMIN",
            "KMAJ",
            "Z",
            "QMIN",
            "QMAJ",
            "S1",
            "S2",
            "FR",
            "BETA",
            "B1",
            "B2",
            "BS",
            "P1",
            "P2",
            "RH1",
            "RH2",
            "VMIN",
            "VMAJ",
            "TAUF",
            "Y",
            "HMOY",
            "Q2G",
            "Q2D",
            "SS",
            "VOL",
            "VOLS",
            "CHAR",
            "ZMAX",
            "TZMA",
            "VZMX",
            "ZMIN",
            "TZMI",
            "VINF",
            "VSUP",
            "BMAX",
            "TOND",
            "QMAX",
            "TQMA",
            "EMAX",
            "ATOT",
            "ZCAS",
            "SURCAS",
            "VOLCAS",
            "QECH",
            "VECH",
        ]
        # Q

        self.exclusion = {
            "steady": [
                "presenceCasiers",
                "elevCoteArrivFront",
                "calcOndeSubmersion",
                "froudeLimCondLim",
                "traitImplicitFrot",
                "implicitNoyauTrans",
                "optimisNoyauTrans",
                "perteChargeAutoElargissement",
                "termesNonHydrostatiques",
                "attenuationConvection",
                "pasTempsVar",
                "nbCourant",
                "repriseCalcul",
                "LigEauInit",
                "modeEntree",
                "fichLigEau",
                "formatFichLig",
                "initialisationAuto",
            ],
            "unsteady": [
                "elevCoteArrivFront",
                "calcOndeSubmersion",
                "froudeLimCondLim",
                "traitImplicitFrot",
                "implicitNoyauTrans",
                "optimisNoyauTrans",
                "perteChargeAutoElargissement",
                "termesNonHydrostatiques",
                "pasTempsVar",
                "nbCourant",
                "repriseCalcul",
                "decentrement",
            ],
            "transcritical": [
                "presenceCasiers",
                "attenuationConvection",
                "compositionLits",
                "repriseCalcul",
                "decentrement",
            ],
        }
        self.create_dico_para()
        self.init_gui()

    def create_dico_para(self):
        self.par = {}
        # requete pour recuperer les parametres dans la base
        kernel_column = {
            "steady": "steady",
            "unsteady": "unsteady",
            "transcritical": "transcritical",
        }.get(self.kernel)
        if kernel_column is None:
            raise ValueError("Unsupported kernel '{}'".format(self.kernel))

        if kernel_column == "steady":
            sql = "SELECT parametre, steady, libelle, gui, gui_type FROM {schema}.parametres;"
        elif kernel_column == "unsteady":
            sql = "SELECT parametre, unsteady, libelle, gui, gui_type FROM {schema}.parametres;"
        else:
            sql = (
                "SELECT parametre, transcritical, libelle, gui, gui_type FROM {schema}.parametres;"
            )
        rows = self.mdb.run_query(sql, fetch=True, schema=True)
        for param, valeur, libelle, gui, gui_type in rows:
            if gui_type == "parameters":
                if param == "variablesStockees":
                    # valeurs = list(map(eval, valeur.title().split()))
                    valeurs = []
                    for var1 in valeur.title().split():
                        valeurs.append(ast.literal_eval(var1))

                    for var, val, lib in zip(self.variables, valeurs, self.libel_var):
                        self.par[var] = {
                            "val": val,
                            "libelle": lib,
                            "gui": True,
                            "gui_type": "parameters",
                        }
                        # self.par[var] = {"val": val, "libelle": lib}
                else:
                    self.par[param] = {}
                    try:
                        self.par[param]["val"] = ast.literal_eval(valeur.title())
                    except (ValueError, SyntaxError):
                        self.par[param]["val"] = valeur

                    self.par[param]["libelle"] = libelle
                    self.par[param]["gui"] = self.str2bool(gui)
                    self.par[param]["gui_type"] = gui_type

    def init_gui(self):
        for param, info in self.par.items():
            # self.mgis.add_info("param {}  info {}".format(param, info))
            if info["gui"] and info["gui_type"] == "parameters":
                obj = getattr(self.ui, param)
                if isinstance(obj, QCheckBox):
                    obj.setChecked(info["val"])
                elif isinstance(obj, QDoubleSpinBox) or isinstance(obj, QSpinBox):
                    obj.setValue(info["val"])
                elif obj == self.ui.evenement:
                    self.ui.evenement.setChecked(info["val"])
                    self.ch_event()
                elif isinstance(obj, QComboBox):
                    if param == "option":
                        val = info["val"] - 1
                    elif param == "compositionLits":
                        val = info["val"]
                    elif param == "critereArret":
                        val = info["val"] - 1
                    elif param == "postProcesseur":
                        val = info["val"] - 1
                    obj.setCurrentIndex(val)
                else:
                    self.mgis.add_info(
                        "param {}  obj {}  val {}".format(param, obj, info["val"]), dbg=True
                    )

                if param in self.exclusion[self.kernel]:
                    obj.hide()
                    if (
                        isinstance(obj, QSpinBox)
                        or isinstance(obj, QDoubleSpinBox)
                        or isinstance(obj, QComboBox)
                    ):
                        getattr(self.ui, "label_" + param).hide()

    def ch_event(self):
        """event change between law and evenment"""
        event = self.ui.evenement.isChecked()
        self.par["evenement"]["val"] = event

    def ch_init_auto(self, checked):
        """Force the init water level when the steady initialisation is enabled.

        :param checked: State of the ``initialisationAuto`` checkbox.
        :type checked: bool
        """
        if checked:
            self.ui.LigEauInit.setChecked(True)
        self.ui.LigEauInit.setEnabled(not checked)

    @staticmethod
    def str2bool(s):
        """string to bool"""
        if "True" in s or "TRUE" in s:
            return True
        else:
            return False

    def selb(self, obj):
        """function selectbox"""
        return lambda: self.selectbox(obj)

    def selectbox(self, box):
        """function allow to select  or not for checkBox"""

        for checkbox in box.findChildren(QCheckBox):
            checkbox.setChecked(box.isChecked())
            # checkbox.setEnabled(True)

    def accept_dialog(self):
        """Modification of the parameters in sql table"""
        var = []
        for param, info in self.par.items():
            if info["gui"]:
                obj = getattr(self.ui, param)
                if param in self.variables:
                    var.append((param, obj))
                    continue
                else:
                    if isinstance(obj, QCheckBox) or isinstance(obj, QRadioButton):
                        val = obj.isChecked()
                    elif isinstance(obj, QComboBox):
                        val = obj.currentIndex()
                        if (
                            param == "option"
                            or param == "critereArret"
                            or param == "postProcesseur"
                        ):
                            val = val + 1
                        elif param == "compositionLits":
                            val = val
                    else:
                        val = obj.value()
                    self.mdb.update_scalar("parametres", self.kernel, "parametre", val, param)

        liste = []
        for var2 in self.variables:
            for param, obj in var:
                if var2 == param:
                    liste.append(str(obj.isChecked()).lower())

        self.mdb.update_scalar(
            "parametres", self.kernel, "parametre", " ".join(liste), "variablesStockees"
        )

        self.close()
