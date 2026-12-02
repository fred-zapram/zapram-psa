\ProvidesClass{zapram}[2026/12/02 Classe Zapram PSA V1.2 - couleurs et identite fournies par le theme]
\LoadClass[a4paper,10pt]{report}

\RequirePackage{geometry} % Handle proper geometry with fancy headers
\RequirePackage{color} % Manage colors
\RequirePackage{hyperref} % Manage links from ToC + regular URLs
\RequirePackage[newlinetospace, newparttoc, nobottomtitles*]{titlesec} % Allow title customization in body area
\RequirePackage{titletoc} % Allow title customization in ToC
\RequirePackage{fontspec} % Allow font management
\RequirePackage{marginnote} % Support margin notes
\RequirePackage{parskip} % Avoid auto indent and handle paragraph spacing
\RequirePackage{fancyhdr} % Allow fancy page style
\RequirePackage{tikz} % Draw colors dot for traffic light
\RequirePackage{lastpage} % Needed to print the page count
\RequirePackage{verbatim} % To allow unformated content
\RequirePackage{listings} % Used for code inclusion
\RequirePackage{ltablex} % Improved table management
\RequirePackage{tabularx} % Improved table management
\RequirePackage{spreadtab} % Computation in tables
\RequirePackage{float} % Improved figure position
\RequirePackage[french]{babel} % Use french version of automatic content (like the date)
\RequirePackage{pdflscape}
\RequirePackage{draftwatermark}
\RequirePackage{todonotes}
\RequirePackage{enumitem}
\RequirePackage{amssymb}
\RequirePackage{pifont}
\RequirePackage[htt]{hyphenat}
\RequirePackage{subcaption}
\RequirePackage{graphicx}
\RequirePackage{booktabs}
\RequirePackage{wrapfig}
\RequirePackage{dirtree}
\RequirePackage{soul} % Manage highligted text
\RequirePackage{kvoptions}
\RequirePackage{xstring}

\SetupKeyvalOptions{
	family = zapram,
	prefix = zapram@
}

%\RequirePackage[british,french]{translation}
%\translationAlias{english}{british}
%\translation{french}

%%% Options

%% Marqueur des informations restant à compléter (surligné en jaune dans le PDF)
\newcommand{\acompleter}[1]{%
	{\setlength{\fboxsep}{1pt}\colorbox{yellow}{\textcolor{black}{#1}}}%
}

%% Identité de la société : nom, mentions légales, coordonnées, couleurs,
%% textes de présentation. Tout se modifie dans zapram-identite.tex.
\InputIfFileExists{zapram-identite.tex}{}{%
	\ClassError{zapram}{Fichier zapram-identite.tex introuvable}{Placez zapram-identite.tex dans le même dossier que zapram.cls.}%
}

% Custom style for href

\hypersetup{
    colorlinks=true,
    breaklinks=true,
    linkcolor={MainCompanyColor},
    citecolor={SecondaryCompanyColor},
    urlcolor={SecondaryCompanyColor}
}


\DeclareStringOption{vault}[\jobname]
\DeclareStringOption[nochange]{declassify}[nochange]
\ProcessKeyvalOptions*

%% Password management

\newcommand{\sourcevolumeforpassword}{\zapram@vault}
% Dossier qui contient les volumes de secrets : /Volumes sur le Mac (image chiffrée montée).
% Zapram PSA le change en écrivant \def\zapramsecretsroot{...} avant \documentclass.
\providecommand{\zapramsecretsroot}{/Volumes}

%% Traffic light commands

\newcommand{\trafficlightcolor}{
	
}

\newcommand{\trafficlightdescription}{
 	
}

\newcommand{\tlpclear}{
	\renewcommand{\trafficlightcolor}{
	\textcolor{white}{\textbf{\hl{ ~TLP CLEAR~ }}}
	}
	
	\renewcommand{\trafficlightdescription}{
	Aucune restriction de diffusion sauf droit d'auteur
	}
}

\newcommand{\tlpgreen}{
	\renewcommand{\trafficlightcolor}{
	\textcolor{green}{\textbf{\hl{ ~TLP GREEN~ }}}
	}
	
	\renewcommand{\trafficlightdescription}{
	Diffusion restreinte aux partenaires et clients
	}
}

\newcommand{\tlpamber}{
	\renewcommand{\trafficlightcolor}{
	\textcolor{orange}{\textbf{\hl{ ~TLP AMBER~ }}}
	}
	
	\renewcommand{\trafficlightdescription}{
	Usage interne \societeNom{} et client uniquement
	}
}

\newcommand{\tlpamberstrict}{
	\renewcommand{\trafficlightcolor}{
	\textcolor{orange}{\textbf{\hl{ ~TLP AMBER+STRICT~ }}}
	}
	
	\renewcommand{\trafficlightdescription}{
	Usage interne \societeNom{} uniquement
	}
}

\newcommand{\tlpred}{
	\renewcommand{\trafficlightcolor}{
	\textcolor{red}{\textbf{\hl{ ~TLP RED~ }}}
	}
	
	\renewcommand{\trafficlightdescription}{
	Diffusion interdite
	}
}

\DeclareOption{clear}{
	\tlpclear
}

\DeclareOption{green}{
	\tlpgreen
}

\DeclareOption{amber}{
	\tlpamber
}

\DeclareOption{amberstrict}{
	\tlpamberstrict
}

\DeclareOption{red}{
	\tlpred
}

\ProcessOptions

\IfFileExists{\zapramsecretsroot/\sourcevolumeforpassword/.marker}{}
{
	\IfStrEqCase{\zapram@declassify}{
		{clear}{\tlpclear}
		{green}{\tlpgreen}
		{amber}{\tlpamber}
		{amberstrict}{\tlpamberstrict}
		{red}{\tlpred}
		{nochange}{}
	}
}

%%% Global settings

% Watermark settings for drafts
\SetWatermarkLightness{0.8}
\SetWatermarkAngle{35}
\SetWatermarkScale{1.3}
\SetWatermarkFontSize{2cm}
\SetWatermarkText{Document intermédiaire}
	
% Avoid single line as much as possible.
\widowpenalty=10000
\clubpenalty=10000

\setlength{\headsep}{2,2cm}

% Support checklist

\newlist{checklist}{itemize}{2}
\setlist[checklist]{label=$\square$}
\newcommand{\tick}{\rlap{$\square$}{\raisebox{1pt}{\hspace{1pt}\ding{51}}}\hspace{-1pt}}
\newcommand{\cross}{\rlap{$\square$}{\raisebox{-0.5pt}{\hspace{1pt}\ding{55}}}\hspace{1pt}}


% Extend URLs break system to all alphabetic char
\expandafter\def\expandafter\UrlBreaks\expandafter{\UrlBreaks
  \do\a\do\b\do\c\do\d\do\e\do\f\do\g\do\h\do\i\do\j
  \do\k\do\l\do\m\do\n\do\o\do\p\do\q\do\r\do\s\do\t
  \do\u\do\v\do\w\do\x\do\y\do\z\do\A\do\B\do\C\do\D
  \do\E\do\F\do\G\do\H\do\I\do\J\do\K\do\L\do\M\do\N
  \do\O\do\P\do\Q\do\R\do\S\do\T\do\U\do\V\do\W\do\X
  \do\Y\do\Z}
  
% Configure linebreak for code listing with red arrow

\lstset{
	frame=l,
	breaklines=true,
	postbreak=\raisebox{0ex}[0ex][0ex]{\ensuremath{\color{red}\hookrightarrow\space}},
    showlines=true,
    basicstyle=\ttfamily
}

\let\EndItemize\enditemize
\def\enditemize{\EndItemize\bigskip}

%%% Custom font

\defaultfontfeatures{Mapping=tex-text,Scale=MatchLowercase}

\renewcommand\large{\@setfontsize\large{14pt}{14}}
\renewcommand\Large{\@setfontsize\Large{16pt}{16}}
\renewcommand\LARGE{\@setfontsize\LARGE{18pt}{18}}
\renewcommand\huge{\@setfontsize\huge{20pt}{20}}
\renewcommand\Huge{\@setfontsize\Huge{40pt}{40}}

%% Polices : Montserrat (titres) et Inter (texte), sous licence OFL.
%% Fichiers .ttf (instances statiques des polices de la charte, licence OFL) dans
%% annexes/latex/polices/ : copiés dans /usr/local/share/fonts par le Dockerfile ;
%% sur le Mac, les installer d'un double-clic. Si une police manque, repli sur
%% TeX Gyre Heros : le document compile quand même, avec un avertissement dans le journal.
\newcommand{\zapram@fontfamily}[3]{%
	\IfFontExistsTF{#2}{%
		\newfontfamily#1[]{#2}%
	}{%
		\ClassWarningNoLine{zapram}{Police '#2' absente, repli sur '#3'}%
		\newfontfamily#1[]{#3}%
	}%
}

\zapram@fontfamily\titlefont{Montserrat Light}{texgyreheros-regular.otf}
\zapram@fontfamily\mainfont{Inter}{texgyreheros-regular.otf}
\zapram@fontfamily\footfont{Inter}{texgyreheros-regular.otf}
\zapram@fontfamily\boldfootfont{Inter SemiBold}{texgyreheros-bold.otf}
\zapram@fontfamily\chapterfont{Montserrat Light}{texgyreheros-regular.otf}
\zapram@fontfamily\sectionfont{Montserrat SemiBold}{texgyreheros-bold.otf}
\zapram@fontfamily\subsectionfont{Montserrat SemiBold}{texgyreheros-bolditalic.otf}
\zapram@fontfamily\subsubsectionfont{Montserrat}{texgyreheros-regular.otf}

\IfFontExistsTF{Inter}{%
	\setmainfont{Inter}[BoldFont={Inter SemiBold}, ItalicFont={Inter}, ItalicFeatures={FakeSlant=0.18},
		BoldItalicFont={Inter SemiBold}, BoldItalicFeatures={FakeSlant=0.18}]%
}{%
	\setmainfont[BoldFont=texgyreheros-bold.otf, ItalicFont=texgyreheros-italic.otf, BoldItalicFont=texgyreheros-bolditalic.otf]{texgyreheros-regular.otf}%
}
%%\setmonofont{Lucida Sans Typewriter}

%%% Custom titles


\newcommand{\chapterforcontract}{
 	\renewcommand*\thesection{\arabic{section}}
}

\newcommand{\chapterforreport}{
 	\renewcommand*\thesection{\arabic{chapter}.\arabic{section}}
}

\newcommand{\partresetchaptercount}{
   \makeatletter
   \@addtoreset{chapter}{part}
   \makeatother  
}

% %% Parts
% \titleformat{\part}
% 	{\vspace*{\fill}\centering\bfseries\color{MainCompanyColor}\Huge} %Format
% 	{Partie \thepart: } %Label before title (like Chaper:)
% 	{0em} %Separation between label and title body
% 	{\vspace*{\fill}} %Code to insert before title body
% 	{\vspace*{\fill}} %Code to insert after title body
% 
% \titlespacing*{\part}
% 	{0pt} %Left margin
% 	{-10ex} %Vertical space before title
% 	{7ex} %Separation between title and text
% 
% \titlecontents{part}
%               [0em]
%               {\addvspace{15pt}\bfseries\partfont\fontsize{13pt}{13pt}\selectfont}
%               {\contentslabel[\relax]{0em}}
%               {}
%               {\hfill\contentspage}


%% Chapters
\titleformat{\chapter}
	{\sectionfont\color{MainCompanyColor}\Huge} %Format
	{} %Label before title (like Chaper:)
	{0em} %Separation between label and title body
	{} %Code to insert before title body
	{} %Code to insert after title body

\titlespacing*{\chapter}
	{0pt} %Left margin
	{-10ex} %Vertical space before title
	{7ex} %Separation between title and text

\titlecontents{chapter}
              [0em]
              {\addvspace{15pt}\chapterfont\fontsize{13pt}{13pt}\selectfont}
              {}
              {}
              {\hfill\contentspage}

%% Sections
\titleformat{\section}
	{\sectionfont\color{MainCompanyColor}\huge} 
	{\thesection} 
	{5pt} 
	{} 
	{} 

\titlespacing*{\section}
	{0pt} 
	{3.5ex} 
	{2.3ex}

\titlecontents{section}
              [1em]
              {\addvspace{2pt}\sectionfont\color{MainCompanyColor}}
              {}
              {}
              {\hfill\contentspage}

%% Sub Sections
\titleformat{\subsection}
	{\sectionfont\color{MainCompanyColor}\LARGE} 
	{\thesubsection} 
	{5pt} 
	{} 
	{} 

\titlespacing*{\subsection}
	{0pt} 
	{3.5ex} 
	{1.5ex}


\titlecontents{subsection}
              [2em]
              {\addvspace{2pt}\subsectionfont\color{MainCompanyColor}}
              {}
              {}
              {\hfill\contentspage}

%% Sub Sub Sections
\titleformat{\subsubsection}
	{\subsubsectionfont\color{MainCompanyColor}\Large} 
	{\thesubsubsection} 
	{5pt} 
	{} 
	{} 

\titlespacing*{\subsubsection}
	{0pt} 
	{3.5ex} 
	{1.5ex}


\titlecontents{subsubsection}
              [3em]
              {\addvspace{2pt}\subsubsectionfont\color{MainCompanyColor}}
              {}
              {}
              {\hfill\contentspage}
              
%%% Custom commands

%% Table options

\newcolumntype{R}{>{\raggedright\arraybackslash}X}
\newcolumntype{L}{>{\raggedleft\arraybackslash}X}
\newcolumntype{C}{>{\centering\arraybackslash}X}

%% Custom command to manage passwords

\sethlcolor{black} %Used for importpassword if password unaccessible

\newcommand{\importpasswordfrom}[2]{
	\IfFileExists{\zapramsecretsroot/#1/#2.txt}
		{\input{\zapramsecretsroot/#1/#2.txt}}
		{\textcolor{white}{\textbf{\hl{ REDACTED }}}}
}

\newcommand{\importcodefrom}[2]{
	\IfFileExists{\zapramsecretsroot/#1/#2}
	{
		\lstinputlisting[]{\zapramsecretsroot/#1/#2}
	}{
		\textcolor{white}{
			\textbf{
				\hl{ REDACTED }
			}
		}
	}
}

\newcommand{\importpassword}[1]{
	\importpasswordfrom{\sourcevolumeforpassword}{#1}		
}
\newcommand{\importcode}[1]{
	\importcodefrom{\sourcevolumeforpassword}{#1}		
}

\newcommand{\redactedcontent}[1]{
	\IfFileExists{\zapramsecretsroot/\sourcevolumeforpassword/.marker}
		{#1}
		{\textcolor{white}{\textbf{\hl{ REDACTED }}}}
}


%%% Custom page style

%% Logo : logo-zapram.pdf (ou logo-zapram.png) fourni par le thème, dans le dossier de compilation.
%% Tant qu'aucun fichier n'existe, un logo texte provisoire est affiché.
\newcommand{\zapramlogo}{%
	\IfFileExists{logo-zapram.pdf}{%
		\includegraphics[height=0.7in,keepaspectratio=true]{logo-zapram.pdf}%
	}{%
		\IfFileExists{logo-zapram.png}{%
			\includegraphics[height=0.7in,keepaspectratio=true]{logo-zapram.png}%
		}{%
			{\sectionfont\addfontfeature{LetterSpace=12}\fontsize{20pt}{20pt}\selectfont\color{MainCompanyColor}\MakeUppercase{\societeNom}}%
		}%
	}%
}

%% Custom page style
\fancypagestyle{zapram}{
	\renewcommand{\headrulewidth}{0pt}
	
	\fancyhf{}
	
	\fancyhead[L]{
		\textbf{\trafficlightdescription}
	}
	
	\fancyhead[R]{
		\zapramlogo
	}
	
	\fancyfoot[L]{
		\trafficlightcolor
	}
	
	\fancyfoot[R]{
		\thepage/\pageref*{LastPage}
	}
	
	\fancyfoot[C]{
		\boldfootfont\fontsize{7pt}{9pt}\selectfont \societeNom{} \footfont \societeAdresse \linebreak \societeTelephone{} • \societeEmail{} • \societeSiteWeb
		\linebreak
		\societeMentionsLegales
	}
}

%% Custom first page

\newcommand{\fancydate}{Version du~: \today}

\newcommand{\fancytitlepage}[3]{
	\begingroup
		\thispagestyle{zapram}	
		\vspace*{\fill}
		
		{\chapterfont\fontsize{40pt}{40pt}\selectfont#2}
		\newline
		\newline
		{\chapterfont\fontsize{25pt}{25pt}\selectfont#3}
		
		\vspace*{\fill}
		
		{\mainfont 
%		\english{Written by:}\french{Auteur :}
		Auteur : #1}
		\newline
		{\mainfont 
%		\english{Last update on:}\french{Version du :} 
		\fancydate}
		
		\vspace*{\fill}
	\endgroup
}


%%% Abstract


\makeatletter
\renewenvironment{abstract}
{     
	\newpage
	\null
	\vfil
	\renewcommand{\abstractname}{Situation}

	\@beginparpenalty\@lowpenalty
		\begin{center}
			\bfseries \color{MainCompanyColor} \huge \abstractname
			\@endparpenalty\@M
		\end{center}
}
{
	\par
	\vfil
	\null
}
\makeatother

%%% Introduction (page de présentation de la société)
%% Les textes sont définis dans zapram-identite.tex :
%% \societePresentation, \societeClientele, \societeCompetences, \societeLogosPartenaires

\newcommand{\zapramintrobody}{%
\mainfont{\chapterfont\fontsize{40pt}{40pt}\selectfont \societeNom}
\newline
\newline
\newline
\newline
\newline

{\sectionfont\fontsize{16pt}{16pt}\selectfont\color{MainCompanyColor}Présentation}

\societePresentation

{\addvspace{2pt}\sectionfont\fontsize{16pt}{16pt}\selectfont\color{MainCompanyColor}Clientèle}

\societeClientele

{\addvspace{2pt}\sectionfont\fontsize{16pt}{16pt}\selectfont\color{MainCompanyColor}Compétences}

\societeCompetences
}

%% Page de présentation avec, en bas de page, les logos partenaires (si définis)
\newcommand{\customintro}{
\newpage
\begingroup
\thispagestyle{zapram}
\zapramintrobody
\vfill
\centering
\societeLogosPartenaires
\vfill
\endgroup}

%% Page de présentation sans logos partenaires
\newcommand{\genericcustomintro}{
\newpage
\begingroup
\thispagestyle{zapram}
\zapramintrobody
\endgroup}

%%% Ready to go
\makeatletter
  \let\ps@plain\ps@zapram
\makeatother
\pagestyle{zapram}
